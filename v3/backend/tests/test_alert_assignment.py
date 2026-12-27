"""Run against an isolated schema on a disposable PostgreSQL instance."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from enum import IntEnum
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text

APP = Path(__file__).resolve().parents[1] / 'source/app'


def load(relative):
    path = APP / relative
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(os.getenv('IRIS_ASSIGNMENT_TEST_URL'), 'Requires a disposable PostgreSQL database')
class AssignmentTests(unittest.TestCase):
    def setUp(self):
        permissions = IntEnum('Permissions', dict(server_administrator=2, alerts_read=4, alerts_write=8))
        with patch.dict('sys.modules', {'app.models.authorization': SimpleNamespace(Permissions=permissions)}):
            self.assignment = load('datamgmt/alerts/alert_assignment.py')
        self.migration = load('alembic/versions/utmn_alert_assignment01.py')
        self.engine = create_engine(os.environ['IRIS_ASSIGNMENT_TEST_URL'])
        self.addCleanup(self.engine.dispose)
        self.schema = 'rr_' + uuid4().hex
        with self.engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {self.schema}'))
            self.select_schema(conn)
            for sql in (
                'CREATE TABLE server_settings (id int PRIMARY KEY)',
                'INSERT INTO server_settings VALUES (1)',
                'CREATE TABLE alert_status (status_id int, status_name text)',
                "INSERT INTO alert_status VALUES (11,'New'), (12,'Assigned'), (13,'Closed'), (5,'Pending'), (1,'Unspecified')",
                'CREATE TABLE "user" (id bigint PRIMARY KEY, name text, "user" text, active bool, is_service_account bool)',
                'INSERT INTO "user" SELECT i, i::text, i::text, i<>4, i=5 FROM generate_series(1,7) i',
                'CREATE TABLE groups (group_id int, group_permissions bigint)',
                'INSERT INTO groups VALUES (1,4),(2,8),(3,14)',
                'CREATE TABLE user_group (user_id bigint, group_id int)',
                'INSERT INTO user_group SELECT i,1 FROM generate_series(1,6) i',
                'INSERT INTO user_group SELECT i,2 FROM generate_series(1,5) i',
                'INSERT INTO user_group VALUES (7,3)',
                'CREATE TABLE user_client (user_id bigint, client_id bigint)',
                'INSERT INTO user_client SELECT i,1 FROM generate_series(1,6) i',
                'INSERT INTO user_client VALUES (2,2)',
            ):
                conn.execute(text(sql))
            with Operations.context(MigrationContext.configure(conn)):
                self.migration.upgrade()
        self.addCleanup(self.cleanup_schema)

    def select_schema(self, conn):
        conn.execute(text(f'SET LOCAL search_path TO {self.schema}'))

    def cleanup_schema(self):
        with self.engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {self.schema} CASCADE'))

    def configure(self):
        with self.engine.begin() as conn:
            self.select_schema(conn)
            conn.execute(text("UPDATE server_settings SET alert_assignment_users = '[3,1,2]'"))

    def assign(self, customer=1, owner=None, status=11, rollback=False):
        alert = SimpleNamespace(alert_owner_id=owner, owner=None, alert_status_id=status,
                                alert_customer_id=customer, alert_resolution_status_id=None)
        with self.engine.begin() as conn:
            self.select_schema(conn)
            self.assignment.assign_new_alert(conn, alert)
            if rollback:
                conn.rollback()
        return alert.alert_owner_id, alert.alert_status_id

    def test_rotation(self):
        self.assertEqual(self.assign(), (None, 11))
        self.configure()
        self.assertEqual(self.assign(owner=2), (2, 11))
        self.assertEqual(self.assign(status=13), (None, 13))
        self.assertEqual(self.assign(customer=3), (None, 11))
        self.assertEqual(self.assign(rollback=True), (3, 12))
        self.assertEqual([self.assign() for _ in range(4)], [(3, 12), (1, 12), (2, 12), (3, 12)])
        self.assertEqual(self.assign(customer=2), (2, 12))
        self.assertEqual(self.assign(status=5), (3, 5))
        self.assertEqual(self.assign(status=1), (1, 12))
        with self.engine.begin() as conn:
            self.select_schema(conn)
            self.assertEqual([u['id'] for u in self.assignment.assignment_candidates(conn)], [1, 2, 3, 7])
            conn.execute(text('UPDATE "user" SET active=false WHERE id=3'))
            conn.execute(text('DELETE FROM user_group WHERE user_id=1 AND group_id=2'))
        self.assertEqual(self.assign(), (2, 12))
        with self.engine.begin() as conn:
            self.select_schema(conn)
            with Operations.context(MigrationContext.configure(conn)):
                self.migration.downgrade()
            self.assertEqual(list(conn.execute(text('SELECT * FROM server_settings')).keys()), ['id'])

    def test_parallel_workers(self):
        self.configure()
        with ThreadPoolExecutor(max_workers=6) as pool:
            counts = Counter(pool.map(self.assign, [1] * 30))
        self.assertEqual(counts, {(1, 12): 10, (2, 12): 10, (3, 12): 10})
