"""Exercise the actual timestamp update and dashboard SQL on disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest
import sqlalchemy as sa


def load(path, imports=None):
    source = Path(__file__).resolve().parents[1] / 'source/app' / path
    spec = importlib.util.spec_from_file_location(source.stem, source)
    module = importlib.util.module_from_spec(spec)
    with patch.dict('sys.modules', {source.stem: module, **(imports or {})}):
        spec.loader.exec_module(module)
    return module


@pytest.fixture
def database():
    url = os.getenv('IRIS_ASSIGNMENT_TEST_URL')
    if not url:
        pytest.skip('Requires a disposable PostgreSQL database')
    schema = 'response_' + uuid4().hex
    engine = sa.create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    previous = load('alembic/versions/utmn_alert_first_response01.py')
    migration = load('alembic/versions/utmn_alert_completion01.py')
    with engine.begin() as conn:
        for sql in (
            f'CREATE SCHEMA {schema}',
            'CREATE TABLE alerts (alert_id int PRIMARY KEY, alert_creation_time timestamp, '
            'alert_customer_id int, alert_severity_id int, alert_status_id int DEFAULT 1, alert_note text)',
            'INSERT INTO alerts (alert_id) VALUES (1)',
            'CREATE TABLE alert_status (status_id int, status_name text)',
            "INSERT INTO alert_status VALUES (1,'New'), (2,'Assigned'), (4,'In progress'), "
            "(5,'Pending'), (6,'Closed'), (7,'Merged'), (8,'Escalated')",
        ):
            conn.execute(sa.text(sql))
        with Operations.context(MigrationContext.configure(conn)):
            previous.upgrade()
            conn.execute(sa.text("UPDATE alerts SET first_response_at='2025-01-01' WHERE alert_id=1"))
            migration.upgrade()
        conn.execute(sa.text('INSERT INTO alerts (alert_id) VALUES (2),(3)'))
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                migration.downgrade()
                assert conn.scalar(sa.text('SELECT first_response_at FROM alerts WHERE alert_id=1')) == datetime(2025, 1, 1)
                previous.downgrade()
            conn.execute(sa.text(f'DROP SCHEMA {schema} CASCADE'))
        engine.dispose()


def change_status(conn, alert_id, status):
    return conn.scalar(sa.text("""
        UPDATE alerts SET alert_status_id = :status WHERE alert_id = :id
        RETURNING closed_or_escalated_at
    """), dict(id=alert_id, status=status))


def test_only_first_closure_or_escalation(database):
    with database.begin() as conn:
        assert conn.scalar(sa.text("UPDATE alerts SET alert_note='triage' WHERE alert_id=1 "
                                   "RETURNING closed_or_escalated_at")) is None
        for status in (2, 4, 5, 7):
            assert change_status(conn, 1, status) is None
        closed = change_status(conn, 1, 6)
        assert closed is not None
        for status in (6, 4, 8, 6):
            assert change_status(conn, 1, status) == closed
        escalated = change_status(conn, 2, 8)
        assert escalated is not None
        assert change_status(conn, 2, 6) == escalated


def test_batch_escalation_and_rollback(database):
    stamp = load('datamgmt/alerts/completion.py').stamp_batch_escalation
    with database.begin() as conn:
        assert change_status(conn, 1, 6) is not None
        conn.rollback()
    with database.begin() as conn:
        assert change_status(conn, 1, 7) is None
        closed = change_status(conn, 2, 6)
        stamp(conn, [1, 2, 3])
        times = conn.scalars(sa.text('SELECT closed_or_escalated_at FROM alerts ORDER BY alert_id')).all()
        assert times[0] is not None and times[0] == times[2]
        assert times[1] == closed


def test_concurrent_transitions(database):
    def respond(status):
        with database.begin() as conn:
            return change_status(conn, 2, status)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(respond, [6, 8] * 4))
    assert results[0] is not None and len(set(results)) == 1


def test_average_and_visibility(database):
    with database.begin() as conn:
        conn.execute(sa.text("""
            INSERT INTO alerts (alert_id, alert_creation_time, closed_or_escalated_at, alert_customer_id, alert_severity_id)
            VALUES (4,'2026-01-01 23:59','2026-01-02 00:01',1,1),
                   (5,'2026-01-02 00:00','2026-01-02 00:04',1,2),
                   (6,'2026-01-02 00:00','2026-01-02 01:00',2,1),
                   (7,'2026-01-02 00:00',NULL,1,1),
                   (8,'2026-01-02 00:30','2026-01-02 00:00',1,1)
        """))
        table = sa.Table('alerts', sa.MetaData(), autoload_with=conn)
        metrics = load('datamgmt/custom_dashboard/named_aggregations.py', {
            'app': NS(db=NS(session=conn)),
            'app.blueprints.iris_user': NS(iris_current_user=NS(id=1, is_authenticated=True)),
            'app.models.alerts': NS(Alert=table.c, AlertCaseAssociation=None, AlertStatus=None,
                                    AlertResolutionStatus=None),
            'app.models.authorization': NS(Permissions=NS(server_administrator=NS(value=2)),
                                           ac_flag_match_mask=lambda p, m: bool(p & m)),
            'app.datamgmt.manage.manage_access_control_db': NS(get_user_clients_id=lambda _uid: [1]),
            'app.iris_engine.access_control.utils': NS(ac_get_effective_permissions_of_user=lambda _u: 0,
                                                       ac_get_fast_user_cases_access=lambda _uid: []),
        })

        def average(start=None, end=None, **filters):
            return metrics.compute_named_aggregation('mean_first_response_seconds', (start, end),
                                                     metrics.ComputedFilters(**filters))

        assert average() == 180
        assert average(severity_id=1) == 120
        assert average(customer_id=2) is None
        assert average(datetime(2026, 1, 2), datetime(2026, 1, 2, 0, 2)) == 120
        assert average(datetime(2026, 1, 3)) is None
