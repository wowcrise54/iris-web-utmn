"""Protect the list projection without requiring a running IRIS stack."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.blueprints.rest.v2.alerts import _AlertsObservablesSummaryDump
from app.datamgmt.alerts import alerts_db
from app.models.alerts import Alert
from app.models.models import CeleryTaskMeta


class AlertProjectionTests(TestCase):
    def test_list_sql_omits_heavy_columns_and_keeps_detail_contract(self):
        opts = alerts_db._alert_list_options(False, {'alert_id', 'alert_title', 'status'})
        projected = str(select(Alert).options(*opts))
        full = str(select(Alert).options(*alerts_db._alert_list_options()))
        for field in ('alert_source_content', 'modification_history', 'alert_context', 'alert_note'):
            self.assertNotIn(field, projected)
            self.assertIn(field, full)
        self.assertIn('alert_title', projected)
        self.assertIn('alert_status_id', projected)

    def test_counts_only_does_not_load_observable_objects(self):
        schema = _AlertsObservablesSummaryDump(['alert_id', 'iocs_count'])
        row = SimpleNamespace(alert_id=5)
        with patch('app.blueprints.rest.v2.alerts.alerts_observables_summary') as preview, \
                patch('app.blueprints.rest.v2.alerts.alerts_queue_metrics', return_value={5: {'iocs_count': 11}}):
            self.assertEqual({'alert_id': 5, 'iocs_count': 11}, schema.dump(row))
            preview.assert_not_called()
        self.assertEqual({'alert_id'}, schema.list_fields)

    def test_unknown_field_falls_back_to_unprojected_query_as_before(self):
        self.assertIsNone(_AlertsObservablesSummaryDump(['does_not_exist']).list_fields)
        self.assertIsNone(_AlertsObservablesSummaryDump(None).list_fields)

    def test_bulk_selection_does_not_load_counts(self):
        schema = _AlertsObservablesSummaryDump(['alert_id', 'alert_tags'])
        row = SimpleNamespace(alert_id=9, alert_tags='a,b')
        with patch('app.blueprints.rest.v2.alerts.alerts_queue_metrics') as metrics:
            self.assertEqual([vars(row)], schema.dump([row], many=True))
            metrics.assert_not_called()

    def test_summary_handles_many_links_duplicates_and_no_verdict(self):
        # Deliberately omit the enrichment, source, reason and coverage columns.
        with Session(create_engine('sqlite://')) as session:
            connection = session.connection()
            for statement in (
                'CREATE TABLE alert_assets_association (alert_id int, asset_id int)',
                'CREATE TABLE alert_iocs_association (alert_id int, ioc_id int)',
                'CREATE TABLE case_assets (asset_id int, asset_name text)',
                'CREATE TABLE alert_analysis (alert_id int, id int, state text, updated datetime, tp int)',
                "INSERT INTO case_assets VALUES (2,'host-2'),(1,'host-1')",
                'INSERT INTO alert_assets_association VALUES (5,2),(5,1)',
                'INSERT INTO alert_iocs_association VALUES (5,1),(5,2),(5,3),(100,4)',
                "INSERT INTO alert_analysis VALUES (5,1,'done','2026-01-01',10),"
                "(5,2,'done','2026-02-01',92),(100,3,'done','2026-03-01',0)"
            ):
                connection.exec_driver_sql(statement)
            with patch.object(alerts_db, 'db', SimpleNamespace(session=session)):
                metrics = alerts_db.get_alert_queue_metrics(
                    [5, 6, 5], {'asset_preview', 'iocs_count', 'assets_count', 'yuki_latest'})
                self.assertEqual({5, 6}, set(metrics))
                self.assertEqual(3, metrics[5]['iocs_count'])
                self.assertEqual(2, metrics[5]['assets_count'])
                self.assertEqual('host-1', metrics[5]['asset_preview'])
                self.assertEqual(92, metrics[5]['yuki_latest']['tp'])
                self.assertEqual({'id', 'state', 'updated', 'tp'}, set(metrics[5]['yuki_latest']))
                self.assertEqual(dict(iocs_count=0, assets_count=0, asset_preview=None, yuki_latest=None),
                                 metrics[6])
                self.assertEqual({5: {'assets_count': 2}}, alerts_db.get_alert_queue_metrics([5], {'assets_count'}))

    def test_new_task_databases_get_the_same_index(self):
        self.assertIn('ix_celery_taskmeta_task_id', {index.name for index in CeleryTaskMeta.__table__.indexes})
