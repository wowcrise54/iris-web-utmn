"""Real SQL transactions with SQLite; app/broker boundaries are inert doubles."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Table, Uuid, create_engine, select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.dialects import postgresql  # noqa: F401  register before temporary sys.modules isolation
from werkzeug.local import LocalProxy

SOURCE = Path(__file__).resolve().parents[1] / 'source'
sys.path.insert(0, str(SOURCE))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, SOURCE / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@contextmanager
def harness(*, json_deserializer=None):
    base = declarative_base()

    association = Table('alert_iocs', base.metadata,
        Column('alert_id', ForeignKey('alerts.id')), Column('ioc_id', ForeignKey('ioc.id')))
    asset_links = Table('alert_assets', base.metadata,
        Column('alert_id', ForeignKey('alerts.id')), Column('asset_id', ForeignKey('case_assets.asset_id')))

    class CaseAssets(base):
        __tablename__ = 'case_assets'
        asset_id = Column(Integer, primary_key=True)
        asset_name = Column(String)
        asset_ip = Column(String)
        asset_description = Column(String)
        date_added = Column(DateTime)

    class IocType(base):
        __tablename__ = 'ioc_type'
        type_id = Column(Integer, primary_key=True)
        type_name = Column(String)

    class Tlp(base):
        __tablename__ = 'tlp'
        tlp_id = Column(Integer, primary_key=True)
        tlp_name = Column(String)

    class Ioc(base):
        __tablename__ = 'ioc'
        id = Column(Integer, primary_key=True)
        ioc_value = Column(String)
        ioc_type_id = Column(ForeignKey('ioc_type.type_id'))
        ioc_tlp_id = Column(ForeignKey('tlp.tlp_id'))
        ioc_description = Column(String)
        ioc_type = relationship(IocType)

    class Module(base):
        __tablename__ = 'iris_modules'
        id = Column(Integer, primary_key=True)
        module_name = Column(String)
        module_config = Column(JSON)
        is_active = Column(Boolean)

    class Alert(base):
        __tablename__ = 'alerts'
        id = Column(Integer, primary_key=True)
        alert_uuid = Column(Uuid, unique=True)
        alert_title = Column(String)
        alert_description = Column(String)
        alert_source_event_time = Column(DateTime)
        alert_customer_id = Column(Integer)
        alert_source = Column(String)
        alert_source_ref = Column(String)
        alert_source_content = Column(JSON)
        modification_history = Column(JSON)
        iocs = relationship(Ioc, secondary=association)
        assets = relationship(CaseAssets, secondary=asset_links)

        @property
        def alert_id(self):
            return self.id

    engine = create_engine('sqlite://', json_deserializer=json_deserializer)
    session = sessionmaker(bind=engine)()
    db = types.SimpleNamespace(Model=base, session=session, engine=engine)
    module_names = ('app', 'app.db', 'app.models', 'app.models.models', 'app.models.errors',
                    'app.models.alerts', 'app.models.iocs', 'app.models.assets', 'app.business', 'app.business.alerts',
                    'app.datamgmt', 'app.datamgmt.alerts', 'app.datamgmt.alerts.alerts_db',
                    'app.iris_engine', 'app.iris_engine.mail', 'app.iris_engine.mail.secrets')
    doubles = {name: types.ModuleType(name) for name in module_names}
    doubles['app.db'].db = db
    doubles['app.models.models'].IrisModule = Module
    doubles['app.models.models'].IocType = IocType
    doubles['app.models.iocs'].Ioc = Ioc
    doubles['app.models.iocs'].Tlp = Tlp
    doubles['app.models.errors'].BusinessProcessingError = ValueError
    doubles['app.models.alerts'].Alert = Alert
    doubles['app.models.assets'].CaseAssets = CaseAssets
    doubles['app.business.alerts'].alerts_create = Mock()
    doubles['app.datamgmt.alerts.alerts_db'].cache_similar_alert = Mock()
    doubles['app.iris_engine.mail.secrets'].encrypt_secret = lambda value: 'encrypted:' + value
    doubles['app.iris_engine.mail.secrets'].decrypt_secret = lambda value: value.removeprefix('encrypted:') if value else None
    celery = types.SimpleNamespace(task=lambda **_kwargs: lambda f: f,
                                   conf=types.SimpleNamespace(beat_schedule={}))
    doubles['app'].celery = celery
    names = ['app.models.maxpatrol', 'app.business.maxpatrol', 'app.business.alert_ioc_extraction', 'maxpatrol_test_tasks']
    original = {name: sys.modules.get(name) for name in names}
    with patch.dict(sys.modules, doubles):
        try:
            models = load('app.models.maxpatrol', 'app/models/maxpatrol.py')
            extraction = load('app.business.alert_ioc_extraction', 'app/business/alert_ioc_extraction.py')
            business = load('app.business.maxpatrol', 'app/business/maxpatrol.py')
            tasks = load('maxpatrol_test_tasks', 'app/iris_engine/maxpatrol/tasks.py')
            base.metadata.create_all(engine)
            session.add_all([Tlp(tlp_id=2, tlp_name='amber'),
                *[IocType(type_name=name) for name in ('ip-src', 'ip-dst', 'domain', 'url', 'md5', 'sha1', 'sha256')]])
            row = Module(id=1, module_name=business.MODULE, is_active=True, module_config=[
                {'param_name': 'siem_url', 'value': 'https://siem.local'},
                {'param_name': 'api_token', 'value': 'encrypted:secret'}])
            session.add(row)
            session.commit()
            config = business.configuration(row)
            yield types.SimpleNamespace(db=db, business=business, models=models, tasks=tasks,
                store=business.IrisStore(1, config), config=config, Module=Module, Alert=Alert,
                alerts=doubles['app.business.alerts'], extraction=extraction,
                cache_similar_alert=doubles['app.datamgmt.alerts.alerts_db'].cache_similar_alert)
        finally:
            session.close()
            engine.dispose()
            for name, value in original.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value


class StorageTests(unittest.TestCase):
    def test_only_enabled_closure_of_a_verified_import_sends_a_transition(self):
        with harness() as h, patch.object(h.business, 'Client') as client:
            module = h.db.session.get(h.Module, 1)
            settings = h.business.public_config(module.module_config)
            setting = next(p for p in settings if p['param_name'] == 'close_incident_on_alert_close')
            self.assertIs(setting['default'], False)
            alert = types.SimpleNamespace(alert_id=42, alert_uuid=uuid4(), alert_source='MaxPatrol SIEM',
                alert_source_ref='incident-id', alert_customer_id=h.config.customer_id,
                status=types.SimpleNamespace(status_name='Closed'))
            h.business.close_linked_incident(alert)
            setting['value'] = True
            module.module_config = [*module.module_config, setting]
            h.business.close_linked_incident(alert)
            h.db.session.add(h.models.MaxPatrolReceipt(source_key=h.config.source_key,
                incident_id=alert.alert_source_ref, alert_uuid=alert.alert_uuid,
                imported_at=datetime.now(timezone.utc)))
            h.db.session.commit()
            alert.status.status_name = 'Merged'
            h.business.close_linked_incident(alert)
            client.assert_not_called()
            alert.status.status_name = 'Closed'
            h.business.close_linked_incident(alert)
            client.return_value.close_incident.assert_called_once_with('incident-id', 42)
            client.return_value.close.assert_called_once()

    def test_background_alert_history_persists_without_a_request_user(self):
        with harness() as h, patch.dict(sys.modules, {
                'app.web': types.SimpleNamespace(current_app=None),
                'app.db': types.SimpleNamespace(db=h.db),
                'app.configuration': types.SimpleNamespace(IrisConfigException=ValueError),
                'app.blueprints.iris_user': types.SimpleNamespace(iris_current_user=LocalProxy(lambda: None)),
        }):
            util = load('maxpatrol_test_util', 'app/util.py')
            alert = h.Alert(alert_title='SIEM alert')
            h.db.session.add(alert)
            util.add_obj_history_entry(alert, 'Alert created', commit=True)
            self.assertEqual(list(alert.modification_history.values()), [
                {'user': 'system', 'user_id': None, 'action': 'Alert created'}])

    def test_import_and_refresh_attach_siem_assets_and_keep_analyst_edits(self):
        with harness() as h:
            def create(alert, *, iocs, assets):
                alert.assets = assets
                h.db.session.add(alert)
                h.db.session.commit()

            h.alerts.alerts_create = create
            incident_id = 'asset-test'
            first = {'assigned_src_host': 'PC-01', 'assigned_src_ip': '10.0.0.1',
                     'dst.ip': '203.0.113.10'}
            h.store.create(incident_id, {'alert_customer_id': h.config.customer_id,
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': incident_id,
                'alert_source_content': {'events': [first, first]}})
            alert = h.store._imported_alert(incident_id)
            self.assertEqual([(asset.asset_name, asset.asset_ip) for asset in alert.assets],
                             [('PC-01', '10.0.0.1')])
            alert.assets[0].asset_name = 'Analyst name'
            alert.assets[0].asset_description = 'Analyst notes'
            h.db.session.commit()

            later = {'assigned_src_host': 'pc-01', 'assigned_src_ip': '10.0.0.1',
                     'assigned_dst_ip': '2001:0db8::2', 'event_src.asset': str(uuid4()),
                     'event_src.fqdn': 'sensor.example.test.', 'event_src.ip': '10.0.0.3'}
            for _ in range(2):
                self.assertTrue(h.store.refresh_events(incident_id, {'events': [later]}))
            alert = h.store._imported_alert(incident_id)
            self.assertEqual(sorted((asset.asset_name, asset.asset_ip) for asset in alert.assets),
                             [('2001:db8::2', '2001:db8::2'), ('Analyst name', '10.0.0.1'),
                              ('sensor.example.test', '10.0.0.3')])
            self.assertEqual(next(asset.asset_description for asset in alert.assets
                                  if asset.asset_name == 'Analyst name'), 'Analyst notes')

    def test_refresh_policy_expires_old_imports_and_throttles_incomplete_graphs(self):
        with harness() as h:
            now = datetime.now(timezone.utc)
            for name, age, collected_min, expected in (
                    ('old', 25, 120, False),
                    ('cooldown', 0.1, 1, False),
                    ('retry', 0.1, 3, True),
                    ('backlog', 2, 61, True)):
                alert_uuid = uuid4()
                h.db.session.add(h.models.MaxPatrolReceipt(source_key=h.config.source_key,
                    incident_id=name, alert_uuid=alert_uuid, imported_at=now - timedelta(hours=age)))
                h.db.session.add(h.Alert(alert_uuid=alert_uuid, alert_customer_id=1,
                    alert_source='MaxPatrol SIEM', alert_source_ref=name, alert_source_content={
                        'event_collection': {'version': 2, 'complete': False,
                            'collected_at': (now - timedelta(minutes=collected_min)).isoformat()}}))
                h.db.session.commit()
                self.assertEqual(h.store.needs_event_refresh(name), expected)
            self.assertEqual(h.store.refresh_candidates(), ['backlog', 'retry'])

    def test_refresh_metadata_and_incident_queries_do_not_deserialize_event_payloads(self):
        def metadata_only(raw):
            value = json.loads(raw)
            if isinstance(value, dict) and 'events' in value:
                raise AssertionError('Full event payload returned to the worker')
            return value

        with harness(json_deserializer=metadata_only) as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            for name, state in (
                    ('due', {'version': 2, 'complete': False}),
                    ('fresh', {'version': 2, 'complete': True,
                               'collected_at': datetime.now(timezone.utc).isoformat()}),
                    ('blocked', {'refresh_blocked': True})):
                h.store.create(name, {'alert_title': name, 'alert_customer_id': 1,
                    'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': name,
                    'alert_source_content': {'incident': {'id': name, 'name': name},
                        'events': [{'body': 'x' * (1024 * 1024)}], 'event_collection': state}})
            self.assertEqual(h.store.refresh_candidates(), ['due'])
            self.assertTrue(h.store.needs_event_refresh('due'))
            self.assertFalse(h.store.needs_event_refresh('fresh'))
            self.assertFalse(h.store.needs_event_refresh('blocked'))
            self.assertFalse(h.store.needs_event_refresh('missing'))
            card = h.store.stored_incident('due')
            self.assertEqual(card, {'id': 'due', 'name': 'due'})
            card['name'] = 'changed outside storage'
            self.assertEqual(h.store.stored_incident('due')['name'], 'due')
            self.assertIsNone(h.store.stored_incident('missing'))

    def test_refresh_projection_queries_keep_customer_source_and_receipt_scope(self):
        with harness() as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            for name, extra in (
                    ('other-customer', {'alert_customer_id': 2}),
                    ('other-source', {'alert_source': 'Other SIEM'}),
                    ('other-reference', {'alert_source_ref': 'different'})):
                h.store.create(name, {'alert_title': name, 'alert_customer_id': 1,
                    'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': name,
                    'alert_source_content': {'incident': {'id': name}}, **extra})
                self.assertFalse(h.store.needs_event_refresh(name))
                self.assertIsNone(h.store.stored_incident(name))
            self.assertEqual(h.store.refresh_candidates(), [])

    def test_refresh_candidates_returns_all_ids_across_metadata_batches(self):
        from uuid import uuid4
        with harness() as h:
            for n in range(205):
                name = str(n)
                alert_uuid = uuid4()
                h.db.session.add(h.models.MaxPatrolReceipt(source_key=h.config.source_key,
                    incident_id=name, alert_uuid=alert_uuid, imported_at=datetime.now(timezone.utc)))
                h.db.session.add(h.Alert(alert_uuid=alert_uuid, alert_title=name, alert_customer_id=1,
                    alert_source='MaxPatrol SIEM', alert_source_ref=name,
                    alert_source_content={'incident': {'id': name}, 'events': []}))
            h.db.session.commit()
            self.assertCountEqual(h.store.refresh_candidates(), [str(n) for n in range(205)])

    def test_active_check_does_not_expire_or_discard_other_loaded_objects(self):
        with harness() as h:
            alert = h.Alert(alert_title='Original title')
            h.db.session.add(alert)
            h.db.session.commit()
            self.assertEqual(alert.alert_title, 'Original title')
            alert.alert_title = 'Pending analyst edit'
            self.assertTrue(h.store.active())
            self.assertEqual(alert.alert_title, 'Pending analyst edit')

    def test_refresh_does_not_deepcopy_existing_evidence_or_mutate_incoming_materials(self):
        class Evidence(dict):
            def __deepcopy__(self, memo):
                raise AssertionError('Full event payload copied')

        def deserialize(raw):
            value = json.loads(raw)
            return Evidence(value) if isinstance(value, dict) and 'events' in value else value

        with harness(json_deserializer=deserialize) as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            uid = '00000006-050d-0642-f000-0000255d3663'
            h.store.create('one', {'alert_title': 'One', 'alert_customer_id': 1,
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': 'one',
                'alert_source_content': {'events': [{'uuid': uid, 'body': 'retained'}],
                    'event_links': {uid: ['old-child']}, '_iris_auto_iocs': [['ip-src', '192.0.2.1']]}})
            materials = {'events': [{'uuid': uid, 'new_null': None, 'count': 0}],
                'event_links': {uid: ['new-child']}, 'event_collection': {'complete': False}}
            self.assertTrue(h.store.refresh_events('one', materials))
            content = h.db.session.query(h.Alert).one().alert_source_content
            self.assertEqual(content['events'], [{'uuid': uid, 'body': 'retained', 'count': 0}])
            self.assertEqual(content['event_links'][uid], ['old-child', 'new-child'])
            self.assertEqual(content['_iris_auto_iocs'], [['ip-src', '192.0.2.1']])
            self.assertIn('new_null', materials['events'][0])
            self.assertEqual(materials['event_links'][uid], ['new-child'])

    def test_refresh_reads_current_payload_when_alert_is_already_in_identity_map(self):
        with harness() as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            h.store.create('one', {'alert_title': 'One', 'alert_customer_id': 1,
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': 'one',
                'alert_source_content': {'events': [], 'custom': 'old'}})
            loaded = h.db.session.query(h.Alert).one()
            h.db.session.execute(h.Alert.__table__.update().values(
                alert_source_content={'events': [], 'custom': 'latest',
                    '_iris_auto_iocs': [['ip-src', '192.0.2.1']]}))
            self.assertEqual(loaded.alert_source_content['custom'], 'old')
            h.store.refresh_events('one', {'events': [{'src.ip': '192.0.2.1'}]})
            self.assertEqual(loaded.alert_source_content['custom'], 'latest')
            self.assertEqual(loaded.iocs, [])
            self.assertEqual(loaded.alert_source_content['_iris_auto_iocs'], [['ip-src', '192.0.2.1']])

    def test_auto_iocs_persist_and_deleted_link_stays_deleted_on_refresh(self):
        with harness() as h:
            def create(alert, **kwargs):
                alert.iocs = kwargs['iocs']
                h.extraction.extract_alert_iocs(alert)
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            h.store.create('ioc', {'alert_title': 'IOC', 'alert_customer_id': 1,
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': 'ioc',
                'alert_source_content': {'events': [{'src.ip': '192.0.2.1'}]}})
            row = h.db.session.query(h.Alert).one()
            self.assertEqual([ioc.ioc_value for ioc in row.iocs], ['192.0.2.1'])
            row.iocs.clear()
            h.db.session.commit()
            h.store.refresh_events('ioc', {'events': [{'src.ip': '192.0.2.1', 'dst.fqdn': 'new.example.org'}]})
            h.db.session.expire_all()
            self.assertEqual([ioc.ioc_value for ioc in row.iocs], ['new.example.org'])
            self.assertIn('dst.fqdn', row.iocs[0].ioc_description)
            h.cache_similar_alert.assert_called_once()
            customer, assets, iocs, alert_id, _ = h.cache_similar_alert.call_args.args
            self.assertEqual((customer, assets, [ioc.ioc_value for ioc in iocs], alert_id),
                             (1, [], ['new.example.org'], row.alert_id))
            previous = row.alert_source_content
            row.alert_source_content = {'events': [{'src.ip': '192.0.2.1'}]}
            h.extraction.extract_alert_iocs(row, previous)
            h.db.session.commit()
            self.assertEqual([ioc.ioc_value for ioc in row.iocs], ['new.example.org'])
            self.assertEqual(h.cache_similar_alert.call_count, 1)

    def test_archived_oversized_incident_is_not_reloaded_into_worker_memory(self):
        with harness() as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            h.store.create('large', {'alert_title': 'Large archive', 'alert_customer_id': 1,
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': 'large',
                'alert_source_content': {'incident': {'id': 'large'},
                    'event_storage': {'kind': 'maxpatrol', 'archived_only': True},
                    'event_collection': {'version': 2, 'complete': False, 'refresh_blocked': True}}})
            self.assertFalse(h.store.needs_event_refresh('large'))
            self.assertEqual(h.store.refresh_candidates(), [])

    def test_create_removes_null_fields_before_database_commit(self):
        with harness() as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()

            h.alerts.alerts_create = create
            raw_body = '{"Original": null}'
            source = {'incident': {'id': 'one', 'assigned': None},
                'events': [{'uuid': '00000006-050d-0642-f000-0000255d3663',
                    '_meta': {'id': '00000006-050d-0642-f000-0000255d3663'},
                    '_whitelisting': {'enabled': True}, '_presentation': ['large'],
                    'subject.account.domain': None, 'body': raw_body,
                    'historical': False, 'count': 0, 'text': '',
                    'nested': {'empty': None, 'present': 'value'},
                    'items': [{'remove': None, 'keep': False}, None]}],
                'incident_refresh_error': None}
            h.store.create('one', {'alert_title': 'One', 'alert_source_content': source})
            h.db.session.expire_all()
            saved = h.db.session.query(h.Alert).one().alert_source_content
            self.assertNotIn('assigned', saved['incident'])
            self.assertNotIn('incident_refresh_error', saved)
            row = saved['events'][0]
            self.assertNotIn('subject.account.domain', row)
            for key in ('_meta', '_whitelisting', '_presentation'):
                self.assertNotIn(key, row)
            self.assertEqual(row['nested'], {'present': 'value'})
            self.assertEqual(row['body'], raw_body)
            self.assertIs(row['historical'], False)
            self.assertEqual(row['count'], 0)
            self.assertEqual(row['text'], '')
            self.assertEqual(row['items'], [{'keep': False}, None])
            self.assertIn('subject.account.domain', source['events'][0])

    def test_refresh_removes_old_and_incoming_null_fields_in_flat_and_tree_data(self):
        with harness() as h:
            from uuid import uuid4
            uid = '00000006-050d-0642-f000-0000255d3663'
            alert_uuid = uuid4()
            h.db.session.add(h.models.MaxPatrolReceipt(source_key=h.config.source_key,
                incident_id='one', alert_uuid=alert_uuid,
                imported_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            h.db.session.add(h.Alert(alert_uuid=alert_uuid, alert_title='Keep analyst title',
                alert_customer_id=1, alert_source='MaxPatrol SIEM', alert_source_ref='one',
                alert_source_content={'custom': {'old_null': None, 'keep': 0},
                    'events': [{'uuid': uid, 'old_null': None, 'body': 'original', '_meta': {'id': uid}, '_presentation': ['old']}],
                    'event_tree': [{'uuid': uid}], 'event_links': {uid: []}}))
            h.db.session.commit()
            h.store.refresh_events('one', {'events': [{'uuid': uid, 'new_null': None, 'flag': False, '_whitelisting': ['new']}],
                'event_tree': [{'uuid': uid}], 'event_collection': {'version': 2, 'complete': False}})
            h.db.session.expire_all()
            saved = h.db.session.query(h.Alert).one()
            self.assertEqual(saved.alert_title, 'Keep analyst title')
            self.assertEqual(saved.alert_source_content['custom'], {'keep': 0})
            row = saved.alert_source_content['events'][0]
            self.assertNotIn('old_null', row)
            self.assertNotIn('new_null', row)
            for key in ('_meta', '_whitelisting', '_presentation'):
                self.assertNotIn(key, row)
            self.assertEqual(row['body'], 'original')
            self.assertIs(row['flag'], False)
            self.assertEqual(saved.alert_source_content['event_tree'][0], {'uuid': uid, 'subevents': []})

    def test_meta_only_uuid_survives_persistence_and_refresh_without_event_copies(self):
        with harness() as h:
            from iris_maxpatrol_module.collector import build_event_materials

            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()

            h.alerts.alerts_create = create
            uid = '00000006-050d-0642-f000-0000255d3663'
            child = '00000006-050d-0642-f000-0000255d3664'
            materials = build_event_materials([
                {'_meta': {'id': uid}, 'subevents': [child], 'body': 'root-raw'},
                {'_meta': {'id': child}, '_presentation': ['large'], 'body': 'child-raw'}])
            h.store.create('one', {'alert_title': 'One', 'alert_customer_id': 1,
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': 'one',
                'alert_source_content': materials})
            h.db.session.expire_all()
            content = h.db.session.query(h.Alert).one().alert_source_content
            self.assertEqual({row['uuid'] for row in content['events']}, {uid, child})
            self.assertEqual(content['event_tree'], [
                {'uuid': uid, 'subevents': [{'uuid': child, 'subevents': []}]}])
            self.assertEqual(json.dumps(content).count('child-raw'), 1)
            self.assertNotIn('_meta', json.dumps(content))
            h.store.refresh_events('one', build_event_materials([
                {'_meta': {'id': child}, 'body': 'child-new'}]))
            h.db.session.expire_all()
            rows = h.db.session.query(h.Alert).one().alert_source_content['events']
            self.assertEqual(len(rows), 2)
            self.assertEqual(next(row['body'] for row in rows if row['uuid'] == child), 'child-new')

    def test_refresh_updates_only_source_materials_and_preserves_previous_events(self):
        with harness() as h:
            from iris_maxpatrol_module.collector import timestamp

            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            uid = '00000006-050d-0642-f000-0000255d3663'
            h.store.create('one', {'alert_title': 'Analyst title', 'alert_customer_id': 1,
                'alert_description': 'Incident from MaxPatrol SIEM',
                'alert_source': 'MaxPatrol SIEM', 'alert_source_ref': 'one',
                'alert_source_content': {'custom': 'preserved', 'incident': {'id': 'one', 'name': 'Saved card'},
                                         'events': [{'uuid': uid, 'body': 'raw'}]}})
            saved = h.store.stored_incident('one')
            self.assertEqual(saved['name'], 'Saved card')
            saved['name'] = 'Changed outside storage'
            self.assertEqual(h.store.stored_incident('one')['name'], 'Saved card')
            self.assertTrue(h.store.needs_event_refresh('one'))
            self.assertEqual(h.store.refresh_candidates(), ['one'])
            incoming = {'events': [{'uuid': uid, 'text': 'normalized', 'correlation_type': 'incident'}],
                        'event_tree': [{'uuid': uid}],
                        'incident': {'id': 'one', 'description': 'Description from SIEM'},
                        'event_collection': {'version': 2, 'complete': True,
                            'collected_at': timestamp(datetime.now(timezone.utc))}}
            self.assertTrue(h.store.refresh_events('one', incoming))
            row = h.db.session.query(h.Alert).one()
            self.assertEqual(row.alert_title, 'Analyst title')
            self.assertEqual(row.alert_description, 'normalized')
            row.alert_description = 'Analyst description'
            h.db.session.commit()
            self.assertTrue(h.store.refresh_events('one', incoming))
            self.assertEqual(row.alert_description, 'Analyst description')
            self.assertEqual(row.alert_source_content['custom'], 'preserved')
            self.assertEqual(row.alert_source_content['events'][0]['body'], 'raw')
            self.assertEqual(row.alert_source_content['events'][0]['text'], 'normalized')
            self.assertFalse(h.store.needs_event_refresh('one'))
            self.assertEqual(h.store.refresh_candidates(), [])
            child = '00000006-050d-0642-f000-0000255d3664'
            grandchild = '00000006-050d-0642-f000-0000255d3665'
            h.store.refresh_events('one', {'events': [{'uuid': child}, {'uuid': grandchild}],
                'event_links': {uid: [child], child: [grandchild], grandchild: []},
                'event_tree': [{'uuid': uid}],
                'event_collection': {'version': 2, 'complete': True,
                    'collected_at': timestamp(datetime.now(timezone.utc))}})
            h.store.refresh_events('one', {'events': [{'uuid': uid}, {'uuid': child}],
                'event_links': {uid: [child], child: []}, 'event_tree': [{'uuid': uid}],
                'event_collection': {'version': 2, 'complete': False}})
            row = h.db.session.query(h.Alert).one()
            self.assertEqual(row.alert_source_content['event_links'][child], [grandchild])
            tree = row.alert_source_content['event_tree'][0]
            self.assertEqual(tree['subevents'][0]['subevents'][0]['uuid'], grandchild)
            h.db.session.delete(row)
            h.db.session.commit()
            self.assertFalse(h.store.needs_event_refresh('one'))

    def test_receipt_atomic_with_alert_and_survives_restart_and_deletion(self):
        with harness() as h:
            def create(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
            h.alerts.alerts_create = create
            h.store.create('one', {'alert_title': 'One'})
            h.db.session.close()
            self.assertTrue(h.business.IrisStore(1, h.config).seen('one'))
            h.db.session.query(h.Alert).delete()
            h.db.session.commit()
            self.assertTrue(h.store.seen('one'))
            with self.assertRaises(IntegrityError):
                h.store.create('one', {'alert_title': 'Duplicate'})
            h.store.rollback()
            self.assertEqual(h.db.session.scalar(select(func.count()).select_from(h.Alert)), 0)

    def test_failure_before_commit_rolls_back_receipt_and_alert(self):
        with harness() as h:
            def fail(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.flush()
                raise RuntimeError('before commit')
            h.alerts.alerts_create = fail
            with self.assertRaises(RuntimeError):
                h.store.create('one', {'alert_title': 'One'})
            h.store.rollback()
            self.assertFalse(h.store.seen('one'))
            self.assertEqual(h.db.session.scalar(select(func.count()).select_from(h.Alert)), 0)

    def test_failure_after_commit_keeps_receipt_and_alert(self):
        with harness() as h:
            def fail(alert, **kwargs):
                h.db.session.add(alert)
                h.db.session.commit()
                raise RuntimeError('hook after commit')
            h.alerts.alerts_create = fail
            with self.assertRaises(RuntimeError):
                h.store.create('one', {'alert_title': 'One'})
            h.store.rollback()
            h.db.session.close()
            self.assertTrue(h.store.seen('one'))
            self.assertEqual(h.db.session.scalar(select(func.count()).select_from(h.Alert)), 1)

    def test_source_identity_scoped_and_token_rotation_keeps_receipts(self):
        with harness() as h:
            config = h.business.Config.from_values
            base = {'siem_url': 'https://siem.local', 'api_token': 'changed'}
            self.assertEqual(h.config.source_key, config(base).source_key)
            self.assertEqual(h.config.source_key, config({**base, 'siem_url': 'https://SIEM.local:443/'}).source_key)
            self.assertNotEqual(h.config.source_key, config({**base, 'customer_id': 2}).source_key)
            self.assertNotEqual(h.config.source_key, config({**base, 'siem_url': 'https://other.local'}).source_key)

    def test_disable_and_configuration_change_prevent_inflight_create(self):
        with harness() as h:
            row = h.db.session.get(h.Module, 1)
            row.is_active = False
            h.db.session.commit()
            self.assertFalse(h.store.active())
            with self.assertRaises(ValueError):
                h.store.create('one', {'alert_title': 'One'})
            row.is_active = True
            row.module_config = [{'param_name': 'siem_url', 'value': 'https://other.local'},
                                 {'param_name': 'api_token', 'value': 'encrypted:secret'}]
            h.db.session.commit()
            self.assertFalse(h.store.active())

    def test_secret_preserved_on_blank_edit_and_masked_on_export(self):
        with harness() as h:
            business = h.business
            encrypted = business.prepare_parameter('api_token', 'secret')
            self.assertNotEqual(encrypted, 'secret')
            self.assertEqual(business.prepare_parameter('api_token', '', encrypted), encrypted)
            values = [{'param_name': 'api_token', 'value': encrypted}]
            self.assertEqual(business.public_config(values)[0]['value'], '')
            self.assertEqual(values[0]['value'], encrypted)

    def test_public_config_updates_saved_lookback_description_without_mutating_settings(self):
        with harness() as h:
            values = [{'param_name': 'lookback_hours', 'value': '72',
                       'param_description': 'Old description'}]
            exported = h.business.public_config(values)
            self.assertIn('24 hours', exported[0]['param_description'])
            self.assertEqual(exported[0]['value'], '72')
            self.assertEqual(values[0]['param_description'], 'Old description')

    def test_poll_interval_and_disabled_module_never_contact_siem(self):
        with harness() as h, patch('maxpatrol_test_tasks.source_lock') as lock, \
                patch('maxpatrol_test_tasks.Client') as client:
            lock.return_value.__enter__.return_value = True
            h.db.session.add(h.models.MaxPatrolPollState(source_key=h.config.source_key,
                last_poll=datetime.now(timezone.utc).replace(tzinfo=None)))
            h.db.session.commit()
            h.tasks.poll(1)
            client.assert_not_called()
            row = h.db.session.get(h.Module, 1)
            row.is_active = False
            h.db.session.commit()
            h.tasks.poll(1)
            client.assert_not_called()

    def test_advisory_lock_released_after_poll_exception_and_invalidated_on_unlock_error(self):
        with harness() as h:
            connection = Mock()
            h.db.engine = MagicMock()
            h.db.engine.connect.return_value.__enter__.return_value = connection
            connection.execute.return_value.scalar.return_value = True
            with self.assertRaises(RuntimeError):
                with h.tasks.source_lock(h.config.source_key) as acquired:
                    self.assertTrue(acquired)
                    raise RuntimeError('poll failed')
            self.assertIn('pg_advisory_unlock', str(connection.execute.call_args.args[0]))
            connection.execute.side_effect = [Mock(scalar=lambda: True), RuntimeError('connection lost')]
            with h.tasks.source_lock(h.config.source_key):
                pass
            connection.invalidate.assert_called_once()

    def test_due_poll_records_attempt_and_closes_client_on_request_failure(self):
        with harness() as h, patch('maxpatrol_test_tasks.source_lock') as lock, \
                patch('maxpatrol_test_tasks.Client') as client, \
                patch('maxpatrol_test_tasks.collect', side_effect=RuntimeError('SIEM unavailable')) as collect:
            lock.return_value.__enter__.return_value = True
            h.tasks.poll(1)
            collect.assert_called_once()
            client.return_value.close.assert_called_once()
            self.assertIsNotNone(h.db.session.get(h.models.MaxPatrolPollState, h.config.source_key))
            # Failed polls respect the interval, avoiding a tight retry loop.
            h.tasks.poll(1)
            self.assertEqual(collect.call_count, 1)


if __name__ == '__main__':
    unittest.main()
