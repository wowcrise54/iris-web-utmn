#  IRIS Source Code
#  Copyright (C) 2026 - DFIR-IRIS
#  contact@dfir-iris.org
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU Lesser General Public
#  License as published by the Free Software Foundation; either
#  version 3 of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
#  Lesser General Public License for more details.
#
#  You should have received a copy of the GNU Lesser General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.

"""A schema shared between requests must keep each load on its own row.

The v2 endpoints build their schemas once per process, and the app runs
on gevent, so two requests can be inside `load()` on the same schema at
once: one suspended on I/O in a hook, the other started meanwhile. Before
#1173 the row being written was parked on the schema itself, and a load
picked up whichever row the latest request had parked there.
"""

from unittest import TestCase
from unittest.mock import patch

from concurrent.futures import ThreadPoolExecutor
import time
from marshmallow_sqlalchemy import SQLAlchemySchema

from app import app
from app.models.alerts import Alert
from app.schema import marshables
from app.schema.marshables import AlertSchema
from app.schema.marshables import ReentrantAutoSchema


def _verify_data_waiting_on_io(_schema, data, **_kwargs):
    # The real hook registers the payload's tags, a commit that hands
    # the worker over to the next greenlet.
    time.sleep(0.005)
    return data


def _alert(identifier, title):
    alert = Alert()
    alert.alert_id = identifier
    alert.alert_title = title
    return alert


def _create_payload(title):
    return {
        'alert_title': title,
        'alert_severity_id': 1,
        'alert_status_id': 1,
        'alert_customer_id': 1,
    }


def _app_model_schemas(schema=SQLAlchemySchema):
    for subclass in schema.__subclasses__():
        if subclass.__module__.startswith('app.') and subclass.opts.model is not None:
            yield subclass
        yield from _app_model_schemas(subclass)


class TestReentrantLoad(TestCase):

    def setUp(self):
        context = app.app_context()
        context.push()
        self.addCleanup(context.pop)

        patcher = patch.object(AlertSchema, 'verify_data', _verify_data_waiting_on_io)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _load_concurrently(self, *loads):
        schema = AlertSchema()
        def load(payload, kwargs):
            with app.app_context():
                return schema.load(payload, **kwargs)
        with ThreadPoolExecutor(max_workers=len(loads)) as pool:
            jobs = [pool.submit(load, payload, kwargs) for payload, kwargs in loads]
            return [job.result(timeout=5) for job in jobs]

    def test_concurrent_updates_each_write_their_own_alert(self):
        first = _alert(1, 'first')
        second = _alert(2, 'second')

        updated_first, updated_second = self._load_concurrently(
            ({'alert_title': 'for first'}, {'instance': first, 'partial': True}),
            ({'alert_title': 'for second'}, {'instance': second, 'partial': True}),
        )

        self.assertIs(first, updated_first)
        self.assertIs(second, updated_second)
        self.assertEqual('for first', first.alert_title)
        self.assertEqual('for second', second.alert_title)

    def test_a_create_alongside_an_update_builds_a_new_alert(self):
        existing = _alert(1, 'existing')

        created, updated = self._load_concurrently(
            (_create_payload('created'), {}),
            ({'alert_title': 'updated'}, {'instance': existing, 'partial': True}),
        )

        self.assertIsNot(existing, created)
        self.assertEqual('created', created.alert_title)
        self.assertIs(existing, updated)
        self.assertEqual('updated', existing.alert_title)

    def test_every_model_schema_is_reentrant(self):
        model_schemas = list(_app_model_schemas())

        self.assertIn(marshables.AlertSchema, model_schemas)
        for schema in model_schemas:
            with self.subTest(schema=schema.__name__):
                self.assertTrue(issubclass(schema, ReentrantAutoSchema))
