"""Exercise the actual timestamp update and dashboard SQL on disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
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


def test_qualifying_actions():
    stamp = Mock(return_value=datetime(2026, 1, 1))
    headers = {}
    web = NS(g=NS(auth_token_user_id=8), has_request_context=lambda: True, request=NS(headers=headers))
    actions = load('business/alert_response.py', {
        'app.web': web, 'app.db': NS(db=NS(session=None)), 'app.auth_login': NS(current_user=None),
        'app.datamgmt.alerts.first_response': NS(stamp_response=stamp),
    })
    before = NS(alert_status_id=1, alert_resolution_status_id=None, alert_note=None,
                response_tracked=True, first_response_at=None, alert_id=10)
    after = NS(**vars(before))
    after.alert_owner_id = 8
    actions.record_alert_edit(before, after)
    headers['X-IRIS-AUTH'] = 'test'
    actions.record_response(after)
    stamp.assert_not_called()
    headers.clear()
    after.alert_note = 'Investigating'
    actions.record_alert_edit(before, after)
    actions.record_response(after)
    stamp.assert_called_once_with(None, 10, 8, None)
    after = NS(**vars(before))
    after.alert_status_id = 4
    actions.record_alert_edit(before, after)
    stamp.assert_called_with(None, 10, 8, 4)
    after = NS(**vars(before))
    after.alert_resolution_status_id = 2
    actions.record_alert_edit(before, after)
    stamp.assert_called_with(None, 10, 8, None)


@pytest.fixture
def database():
    url = os.getenv('IRIS_ASSIGNMENT_TEST_URL')
    if not url:
        pytest.skip('Requires a disposable PostgreSQL database')
    schema = 'response_' + uuid4().hex
    engine = sa.create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    migration = load('alembic/versions/utmn_alert_first_response01.py')
    with engine.begin() as conn:
        for sql in (
            f'CREATE SCHEMA {schema}',
            'CREATE TABLE alerts (alert_id int PRIMARY KEY, alert_creation_time timestamp, '
            'alert_customer_id int, alert_severity_id int)',
            'INSERT INTO alerts (alert_id) VALUES (1)',
            'CREATE TABLE "user" (id int, active bool, is_service_account bool)',
            'INSERT INTO "user" VALUES (1,true,false),(2,true,true),(3,false,false)',
            'CREATE TABLE alert_status (status_id int, status_name text)',
            "INSERT INTO alert_status VALUES (2,'Assigned'), (4,'In progress')",
        ):
            conn.execute(sa.text(sql))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        conn.execute(sa.text('INSERT INTO alerts (alert_id) VALUES (2),(3)'))
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                migration.downgrade()
            conn.execute(sa.text(f'DROP SCHEMA {schema} CASCADE'))
        engine.dispose()


def test_first_response_once(database):
    stamp = load('datamgmt/alerts/first_response.py').stamp_response
    with database.begin() as conn:
        assert stamp(conn, 1, 1) is None  # pre-migration
        assert stamp(conn, 2, 2) is None  # service
        assert stamp(conn, 2, 3) is None  # deactivated
        assert stamp(conn, 2, 1, 2) is None  # assignment
        assert stamp(conn, 2, 1, 4) is not None
        conn.rollback()

    def respond(_):
        with database.begin() as conn:
            return stamp(conn, 2, 1, 4)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(respond, range(8)))
    assert results.count(None) == 7
    with database.begin() as conn:
        assert stamp(conn, 2, 1) is None
        assert conn.scalar(sa.text('SELECT first_response_at FROM alerts WHERE alert_id=2')) in results


def test_average_and_visibility(database):
    with database.begin() as conn:
        conn.execute(sa.text("""
            INSERT INTO alerts (alert_id, alert_creation_time, first_response_at, alert_customer_id, alert_severity_id)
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
