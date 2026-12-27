"""Native module settings and transactional incident ingestion."""
import copy
import logging
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from itertools import chain
from uuid import UUID, uuid5

from app.db import db
from app.models.errors import BusinessProcessingError
from app.models.models import IrisModule
from app.models.maxpatrol import MaxPatrolReceipt
from app.iris_engine.mail.secrets import encrypt_secret, decrypt_secret
from iris_maxpatrol_module.collector import (
    CLOSE_INCIDENT_PARAMETER, LOOKBACK_DESCRIPTION, Client, Config, positive_int, event_uuid,
    render_event_tree, compact_alert_source, incident_description, resolve_incident_description,
)
from iris_maxpatrol_module.edr import EDR_RESPONSE_PARAMETER, ENABLED_PARAMETER, execution_enabled

MODULE = 'iris_maxpatrol_module'
NAMESPACE = UUID('dc32cd4f-0440-4f48-b09e-e3aeb86cf716')
EVENT_REFRESH_WINDOW = timedelta(hours=24)
log = logging.getLogger(__name__)


def _asset_text(value):
    if isinstance(value, str):
        value = value.strip()
        if len(value) <= 253 and value.isprintable() and not any(char.isspace() for char in value):
            return value.rstrip('.') or None
    return None


def _asset_ip(value):
    try:
        return str(ip_address(value)) if isinstance(value, str) else None
    except ValueError:
        return None


def _new_siem_assets(content, existing=()):
    events = content.get('events') if isinstance(content, dict) else None
    if not isinstance(events, list) or not events:
        return []

    from app.models.assets import CaseAssets

    names = {name.casefold() for asset in existing if (name := _asset_text(asset.asset_name))}
    addresses = {address for asset in existing if (address := _asset_ip(asset.asset_ip))}
    added = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for event in events:
        if not isinstance(event, dict):
            continue
        for role in ('src', 'dst', 'event_src'):
            host = _asset_text(event.get(f'assigned_{role}_host')) if role != 'event_src' else None
            address = _asset_ip(event.get(f'assigned_{role}_ip')) if role != 'event_src' else None
            if event_uuid({'uuid': event.get(f'{role}.asset')}):
                host = host or next((name for field in ('fqdn', 'host', 'hostname')
                                     if (name := _asset_text(event.get(f'{role}.{field}')))), None)
                address = address or _asset_ip(event.get(f'{role}.ip'))
            name = host or address
            if not name or name.casefold() in names or address in addresses:
                continue
            added.append(CaseAssets(asset_name=name, asset_ip=address, date_added=now,
                                    asset_description='Automatically extracted from MaxPatrol SIEM'))
            names.add(name.casefold())
            if address:
                addresses.add(address)
    return added


def event_collected_at(state):
    try:
        collected = datetime.fromisoformat(state['collected_at'].replace('Z', '+00:00'))
        return collected if collected.tzinfo else collected.replace(tzinfo=timezone.utc)
    except (KeyError, ValueError, TypeError, AttributeError):
        return datetime.min.replace(tzinfo=timezone.utc)


def configuration(row):
    values = {p['param_name']: p.get('value', p.get('default')) for p in row.module_config or []}
    values['api_token'] = decrypt_secret(values.get('api_token'))
    return Config.from_values(values)


def prepare_parameter(name, value, existing=None):
    if name == 'api_token':
        if value in (None, '', '********') and existing:
            return existing
        if not isinstance(value, str) or not value.strip() or '\r' in value or '\n' in value:
            raise BusinessProcessingError('API token is required')
        return encrypt_secret(value.strip())
    try:
        if name in ('customer_id', 'interval', 'lookback_hours', 'timeout', 'severity_id', 'status_id'):
            maximum = {'interval': 86400, 'lookback_hours': 8760, 'timeout': 600}.get(name, 2147483647)
            return str(positive_int(value, name, maximum))
        if name in ('siem_url', 'verify_tls'):
            config = Config.from_values({'siem_url': 'https://placeholder.invalid', 'api_token': 'placeholder', name: value})
            return config.url if name == 'siem_url' else config.verify_tls
    except ValueError as exc:
        raise BusinessProcessingError(str(exc)) from None
    return value


def public_config(parameters):
    result = with_optional_parameters(parameters)
    for parameter in result:
        if parameter['param_name'] == ENABLED_PARAMETER:
            parameter['value'] = execution_enabled(parameters)
        if parameter['param_name'] == 'lookback_hours':
            parameter['param_description'] = LOOKBACK_DESCRIPTION
        if parameter['param_name'] == 'api_token':
            parameter['has_value'] = bool(parameter.get('value'))
            parameter['value'] = ''
    return result


def with_optional_parameters(parameters):
    result = copy.deepcopy(parameters or [])
    names = {parameter['param_name'] for parameter in result}
    for parameter in (EDR_RESPONSE_PARAMETER, CLOSE_INCIDENT_PARAMETER):
        if parameter['param_name'] not in names:
            result.append(parameter.copy())
    return result


def incident_closure_enabled(parameters):
    return any(parameter['param_name'] == CLOSE_INCIDENT_PARAMETER['param_name']
               and parameter.get('value') is True for parameter in parameters or ())


def close_linked_incident(alert):
    if (alert.alert_source != 'MaxPatrol SIEM' or not alert.alert_source_ref
            or not alert.status or alert.status.status_name != 'Closed'):
        return

    row = db.session.query(IrisModule).filter_by(module_name=MODULE, is_active=True).first()
    if not row or not incident_closure_enabled(row.module_config):
        return

    config = configuration(row)
    if alert.alert_customer_id != config.customer_id:
        return

    incident_id = alert.alert_source_ref
    receipt = db.session.get(MaxPatrolReceipt, (config.source_key, incident_id))
    if receipt is None or receipt.alert_uuid != alert.alert_uuid:
        return

    client = Client(config)
    try:
        client.close_incident(incident_id, alert.alert_id)
        log.info('MaxPatrol incident closed: alert_id=%s', alert.alert_id)
    finally:
        client.close()


class IrisStore:
    def __init__(self, module_id, config):
        self.module_id = module_id
        self.config = config

    def active(self):
        row = db.session.query(IrisModule.is_active, IrisModule.module_name, IrisModule.module_config).filter(
            IrisModule.id == self.module_id).first()
        return bool(row and row.is_active and row.module_name == MODULE and configuration(row) == self.config)

    def seen(self, incident_id):
        return db.session.get(MaxPatrolReceipt, (self.config.source_key, incident_id)) is not None

    def _imported_alert_query(self, *columns):
        from app.models.alerts import Alert
        return db.session.query(*columns).select_from(MaxPatrolReceipt).join(Alert,
            Alert.alert_uuid == MaxPatrolReceipt.alert_uuid).filter(
                MaxPatrolReceipt.source_key == self.config.source_key,
                Alert.alert_customer_id == self.config.customer_id,
                Alert.alert_source == 'MaxPatrol SIEM',
                Alert.alert_source_ref == MaxPatrolReceipt.incident_id)

    def _imported_alert(self, incident_id):
        from app.models.alerts import Alert
        return self._imported_alert_query(Alert).filter(
            MaxPatrolReceipt.incident_id == incident_id).populate_existing().first()

    def needs_event_refresh(self, incident_id):
        from app.models.alerts import Alert
        row = self._recent_imports(Alert.alert_source_content['event_collection']).filter(
            MaxPatrolReceipt.incident_id == incident_id).first()
        return bool(row and self._event_refresh_due(row[0]))

    def _recent_imports(self, *columns):
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - EVENT_REFRESH_WINDOW
        return self._imported_alert_query(*columns).filter(MaxPatrolReceipt.imported_at >= cutoff)

    def stored_incident(self, incident_id):
        from app.models.alerts import Alert
        row = self._imported_alert_query(Alert.alert_source_content['incident']).filter(
            MaxPatrolReceipt.incident_id == incident_id).first()
        incident = row[0] if row else None
        if isinstance(incident, dict) and incident.get('id') == incident_id:
            return incident
        return None

    def refresh_candidates(self):
        from app.models.alerts import Alert
        rows = self._recent_imports(
            MaxPatrolReceipt.incident_id, Alert.alert_source_content['event_collection']).yield_per(100)
        candidates = [(event_collected_at(state), incident_id) for incident_id, state in rows
                      if self._event_refresh_due(state)]
        return [incident_id for _, incident_id in sorted(candidates)]

    def _event_refresh_due(self, state):
        if not isinstance(state, dict):
            return True
        if state.get('refresh_blocked') is True:
            # The migration retained an oversized archive; do not rebuild it in worker RAM.
            return False
        if state.get('version') != 2:
            return True
        cooldown = 300 if state.get('complete') else 120
        elapsed = datetime.now(timezone.utc) - event_collected_at(state)
        return elapsed.total_seconds() >= max(cooldown, self.config.interval)

    def refresh_events(self, incident_id, materials):
        if not self.active():
            raise ValueError('MaxPatrol module disabled or settings changed')
        alert = self._imported_alert(incident_id)
        if not alert:
            return False
        previous_content = alert.alert_source_content if isinstance(alert.alert_source_content, dict) else {}
        content = dict(previous_content)
        # Retain earlier evidence if a later attempt returns only a partial graph.
        events, unidentified = {}, []
        for row in chain(content.get('events') or [], materials.get('events') or []):
            uid = event_uuid(row)
            if uid:
                events[uid] = {**events[uid], **row} if uid in events else row
            elif row not in unidentified:
                unidentified.append(row)
        old_roots = [node.get('uuid') for node in content.get('event_tree') or []]
        links = dict(content.get('event_links') or {})
        if not (materials.get('event_collection') or {}).get('complete'):
            for uid, children in (materials.get('event_links') or {}).items():
                links[uid] = list(dict.fromkeys([*links.get(uid, []), *children]))
            roots = [*old_roots, *(node.get('uuid') for node in materials.get('event_tree') or [])]
        else:
            links = materials.get('event_links') or links
            roots = [node.get('uuid') for node in materials.get('event_tree') or []]
        content.update(materials)
        content['events'] = [*events.values(), *unidentified]
        if incident_description(alert.alert_description) is None:
            description = resolve_incident_description(content.get('incident'), content['events'])
            if description is not None:
                alert.alert_description = description
        content['event_links'] = links
        content['event_tree'] = render_event_tree(roots, events, links)
        alert.alert_source_content = compact_alert_source(content)
        from app.business.alert_ioc_extraction import extract_alert_iocs
        extract_alert_iocs(alert, previous_content)
        assets = _new_siem_assets(content, alert.assets)
        if assets:
            from app.datamgmt.alerts.alerts_db import cache_similar_alert

            alert.assets.extend(assets)
            cache_similar_alert(alert.alert_customer_id, assets, [], alert.alert_id, alert.alert_source_event_time)
        db.session.commit()
        return True

    def create(self, incident_id, payload):
        from app.business.alerts import alerts_create
        from app.models.alerts import Alert
        if not self.active():
            raise ValueError('MaxPatrol module disabled or settings changed')
        payload = dict(payload)
        if 'alert_source_content' in payload:
            payload['alert_source_content'] = compact_alert_source(payload['alert_source_content'])
        alert_uuid = uuid5(NAMESPACE, self.config.source_key + ':' + incident_id)
        alert = Alert(alert_uuid=alert_uuid, **payload)
        # alerts_create's first commit persists both rows. Post-commit hook failures
        # cannot cause duplicate delivery; a pre-commit failure rolls back both.
        db.session.add(MaxPatrolReceipt(source_key=self.config.source_key, incident_id=incident_id,
                                       alert_uuid=alert_uuid,
                                       imported_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        alerts_create(alert, iocs=[], assets=_new_siem_assets(alert.alert_source_content))

    def rollback(self):
        db.session.rollback()
