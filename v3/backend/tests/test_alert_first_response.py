"""Exercise the actual timestamp update and dashboard SQL on disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import registry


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
    owner_migration = load('alembic/versions/utmn_alert_owner01.py')
    with engine.begin() as conn:
        for sql in (
            f'CREATE SCHEMA {schema}',
            'CREATE TABLE alerts (alert_id int PRIMARY KEY, alert_creation_time timestamp, '
            'alert_customer_id int, alert_severity_id int, alert_owner_id bigint, alert_status_id int DEFAULT 1, alert_note text)',
            'CREATE TABLE "user" (id bigint PRIMARY KEY, name text, "user" text)',
            '''INSERT INTO "user" VALUES (10,'Anna','ann'), (20,'Boris','boris'), (30,'Other','other')''',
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
            conn.execute(sa.text("INSERT INTO alerts (alert_id, alert_owner_id, closed_or_escalated_at) "
                                 "VALUES (99, 30, '2025-01-02')"))
            owner_migration.upgrade()
            assert conn.scalar(sa.text('SELECT completion_owner_id FROM alerts WHERE alert_id=99')) is None
            conn.execute(sa.text('DELETE FROM alerts WHERE alert_id=99'))
        conn.execute(sa.text('INSERT INTO alerts (alert_id) VALUES (2),(3)'))
    try:
        yield engine
    finally:
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                owner_migration.downgrade()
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


def test_owner_frozen_at_first_completion(database):
    stamp = load('datamgmt/alerts/completion.py').stamp_batch_escalation
    with database.begin() as conn:
        conn.execute(sa.text('UPDATE alerts SET alert_owner_id = 10 WHERE alert_id IN (1, 2)'))
        conn.execute(sa.text('UPDATE alerts SET alert_status_id=6, alert_owner_id=20 WHERE alert_id=1'))
        change_status(conn, 2, 7)
        stamp(conn, [2])
        change_status(conn, 3, 8)
        conn.execute(sa.text('UPDATE alerts SET alert_owner_id=30, alert_status_id=4'))
        conn.execute(sa.text('UPDATE alerts SET alert_status_id=8'))
        assert conn.scalars(sa.text('SELECT completion_owner_id FROM alerts ORDER BY alert_id')).all() == [20, 10, None]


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

        class User:
            pass

        mapping = registry()
        mapping.map_imperatively(User, sa.Table('user', sa.MetaData(), autoload_with=conn))
        metrics = load('datamgmt/custom_dashboard/named_aggregations.py', {
            'app': NS(db=NS(session=conn)),
            'app.blueprints.iris_user': NS(iris_current_user=NS(id=1, is_authenticated=True)),
            'app.models.alerts': NS(Alert=table.c, AlertCaseAssociation=None, AlertStatus=None,
                                    AlertResolutionStatus=None),
            'app.models.authorization': NS(User=User, Permissions=NS(server_administrator=NS(value=2)),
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

        assert metrics.completion_owners() == []
        conn.execute(sa.text('UPDATE alerts SET completion_owner_id=CASE WHEN alert_id=6 THEN 30 ELSE 10 END '
                             'WHERE alert_id IN (4,5,6)'))
        conn.execute(sa.text('''INSERT INTO alerts
            (alert_id, alert_creation_time, closed_or_escalated_at, alert_customer_id, alert_severity_id, completion_owner_id)
            VALUES (9,'2026-01-02 00:00','2026-01-02 00:05',1,1,20)'''))
        conn.execute(sa.text('UPDATE alerts SET alert_owner_id=30'))
        assert [o['id'] for o in metrics.completion_owners()] == [10, 20]
        assert average(completion_owner_id=10) == 180
        assert average(completion_owner_id=30) is None
        assert average() == 220
        groups = metrics.completion_by_owner((None, None), metrics.ComputedFilters())
        assert groups == [
            dict(id=20, label='Boris (@boris)', count=1, seconds=300),
            dict(id=10, label='Anna (@ann)', count=2, seconds=180),
        ]
        scoped = metrics.ComputedFilters(completion_owner_id=10, severity_id=1)
        assert metrics.completion_by_owner((None, None), scoped)[0]['seconds'] == 120
        assert metrics.completion_by_owner((datetime(2026, 1, 3), None), scoped) == []
        check_rendered_widgets(metrics)
        conn.execute(sa.text('DELETE FROM "user" WHERE id=10'))
        assert metrics.completion_by_owner((None, None), scoped)[0]['label'] == '#10'


def check_rendered_widgets(metrics):
    # Keep the real renderer and PostgreSQL query, stub HTTP registration and auth.
    business = MagicMock(ComputedFilters=metrics.ComputedFilters, QueryExecutionError=ValueError,
                         completion_by_owner=metrics.completion_by_owner,
                         compute_named_aggregation=metrics.compute_named_aggregation)
    api = load('blueprints/rest/v2/custom_dashboards.py', {
        'app.web': MagicMock(), 'marshmallow': MagicMock(), 'app.blueprints.access_controls': MagicMock(),
        'app.blueprints.iris_user': MagicMock(), 'app.blueprints.rest.api_doc': MagicMock(),
        'app.blueprints.rest.endpoints': MagicMock(), 'app.models.authorization': MagicMock(),
        'app.business.custom_dashboards': business,
    })
    presets = {p['id']: p for p in api._WIDGET_PRESETS}

    def render(preset, owner=None):
        filters = api._extract_filters({'filters': {'completion_owner_id': owner}})
        return api._render_widget(preset, (None, None), filters)

    table = presets['preset-response-by-owner-table']
    bar = presets['preset-response-by-owner-bar']
    rows = render(table)['rows']
    assert [row['group_values'][0] for row in rows] == [20, 10]
    assert [cell['formatted_value'] for cell in rows[1]['value_cells']] == ['2', '00:03:00']
    assert render(bar)['datasets'][0]['data'] == [300, 180]
    assert render(bar, 10)['labels'] == ['Anna (@ann)']
    assert render(table, 30)['rows'] == []
    pinned = dict(presets['preset-alert-first-response'], options={'completion_owner_id': 10})
    assert render(pinned)['value'] == 180
    assert render(pinned, 20)['value'] is None
    assert render(presets['preset-alert-first-response'], 20)['value'] == 300
    with pytest.raises(ValueError):
        render(bar, True)
