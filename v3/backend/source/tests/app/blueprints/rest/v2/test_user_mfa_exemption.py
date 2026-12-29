"""Account MFA policy, distinct from resetting an authenticator."""
from importlib import import_module
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

from app import app
from app.blueprints.rest.v2.auth import _mfa_status_for
from app.blueprints.rest.v2.manage_routes import users as routes
from app.schema.marshables import UserSchema, UserSchemaForAPIV2


class TestUserMfaExemption(TestCase):
    def setUp(self):
        self.user = SimpleNamespace(id=8, mfa_exempt=False, mfa_setup_complete=True, mfa_secrets='linked')
        self.addCleanup(patch.stopall)
        self.demo = patch.object(routes, 'demo_mode_blocks_mfa', return_value=False).start()
        patch.object(routes, 'protect_demo_mode_user', return_value=False).start()
        patch.object(routes, 'iris_current_user', SimpleNamespace(id=7)).start()
        query = patch.object(routes, 'User').start().query
        self.lookup = query.filter_by.return_value.populate_existing.return_value.with_for_update.return_value.first
        self.lookup.return_value = self.user
        self.revoke = patch.object(routes, 'user_auth_sessions_revoke_all_of_user', return_value=2).start()
        self.audit = patch.object(routes, 'track_activity').start()

    def update(self, body, identifier=8):
        with app.test_request_context('/', method='PUT', json=body):
            return routes.set_user_mfa_exemption.__wrapped__(identifier)

    @patch('app.business.auth.mfa_is_enforced', return_value=True)
    def test_only_the_selected_user_is_exempt_and_restore_keeps_enrollment(self, _policy):
        for exempt in (True, False):
            with self.subTest(exempt=exempt):
                self.assertEqual(self.update({'exempt': exempt}).status_code, 200)
                self.assertEqual(_mfa_status_for(self.user)['mfa_required'], not exempt)
                self.assertTrue(_mfa_status_for(SimpleNamespace(mfa_setup_complete=False))['mfa_required'])
                self.assertEqual(self.user.mfa_secrets, 'linked')
                self.assertTrue(self.user.mfa_setup_complete)
                self.revoke.assert_called_once_with(8, commit=False)
                self.audit.assert_called_once()
                self.assertIn('#8', self.audit.call_args.args[0])
                self.audit.reset_mock()
                self.revoke.reset_mock()
                self.assertEqual(self.update({'exempt': exempt}).status_code, 200)
                self.revoke.assert_not_called()
                self.audit.assert_not_called()

    def test_invalid_requests_never_change_policy(self):
        for body in ({}, {'exempt': 1}, {'exempt': 'false'}, {'exempt': True, 'user_id': 9}):
            self.assertEqual(self.update(body).status_code, 400)
        self.assertEqual(self.update({'exempt': True}, identifier=7).status_code, 403)
        self.demo.return_value = True
        self.assertEqual(self.update({'exempt': True}).status_code, 403)
        self.lookup.assert_not_called()
        self.demo.return_value = False
        self.lookup.return_value = None
        self.assertEqual(self.update({'exempt': True}).status_code, 404)
        self.revoke.assert_not_called()
        self.audit.assert_not_called()

    def test_existing_and_new_users_default_to_server_policy(self):
        migration = import_module('app.alembic.versions.a6c491f832de_user_mfa_exemption')
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            sql = conn.exec_driver_sql
            sql('CREATE TABLE "user" (id INTEGER PRIMARY KEY)')
            sql('INSERT INTO "user" (id) VALUES (1)')
            migration.upgrade()
            sql('INSERT INTO "user" (id) VALUES (2)')
            self.assertEqual(sql('SELECT mfa_exempt FROM "user"').scalars().all(), [False, False])
            sql('UPDATE "user" SET mfa_exempt = true WHERE id = 1')
            migration.upgrade()
            self.assertEqual(sql('SELECT mfa_exempt FROM "user" ORDER BY id').scalars().all(), [True, False])

    def test_not_writable_through_profile_or_generic_admin_edits(self):
        self.assertNotIn('mfa_exempt', UserSchema().fields)
        schema = UserSchemaForAPIV2()
        self.assertNotIn('mfa_exempt', schema.fields)
        self.assertTrue(schema.fields['user_mfa_exempt'].dump_only)
        self.assertEqual(routes._filter_admin_user_payload({'mfa_exempt': True, 'user_mfa_exempt': True}), {})
