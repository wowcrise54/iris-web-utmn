from iris_interface.IrisModuleInterface import IrisModuleInterface, IrisModuleTypes
from iris_interface.IrisInterfaceStatus import IIStatus, I2CodeSuccess
from iris_maxpatrol_module.collector import CLOSE_INCIDENT_PARAMETER, LOOKBACK_DESCRIPTION
from iris_maxpatrol_module.edr import EDR_RESPONSE_PARAMETER


def parameter(name, label, default, description='', mandatory=True, kind='string'):
    return {'param_name': name, 'param_human_name': label, 'default': default,
            'param_description': description, 'mandatory': mandatory, 'type': kind}


STATUS_HOOK = 'on_postload_alert_status_update'


class IrisMaxPatrolInterface(IrisModuleInterface):
    _module_name = 'MaxPatrol SIEM'
    _module_description = 'Automatic MaxPatrol incident ingestion as IRIS alerts, with persistent deduplication.'
    _module_version = '1.0.0'
    _interface_version = '1.2.0'
    _module_type = IrisModuleTypes.module_processor
    _pipeline_support = False
    _pipeline_info = {}
    _default_enabled = False
    _module_configuration = [
        parameter('siem_url', 'MaxPatrol SIEM HTTPS URL', '', 'Example: https://siem.example.org'),
        parameter('api_token', 'API token', '', 'Encrypted at rest; use an account allowed to read incidents and events.',
                  kind='sensitive_string'),
        parameter('customer_id', 'IRIS customer ID', '1'),
        parameter('interval', 'Polling interval (seconds)', '30', '1–86400; worker checks due sources every 5 seconds.'),
        parameter('lookback_hours', 'Lookback (hours)', '72', LOOKBACK_DESCRIPTION),
        parameter('timeout', 'HTTP request timeout (seconds)', '60', '1–600 per API request.'),
        parameter('severity_id', 'IRIS alert severity ID', '1', 'Default matches the supplied exporter.'),
        parameter('status_id', 'IRIS alert status ID', '5', 'Default matches the supplied exporter.'),
        parameter('verify_tls', 'Проверять TLS-сертификат (true / false)', True,
                  'Disable only for appliances whose certificate cannot be verified.', mandatory=False, kind='bool'),
        EDR_RESPONSE_PARAMETER,
        CLOSE_INCIDENT_PARAMETER,
    ]

    def register_hooks(self, module_id):
        from app.business.maxpatrol import incident_closure_enabled
        from app.datamgmt.iris_engine.modules_db import get_module_config_from_id
        from app.db import db

        config, _, _ = get_module_config_from_id(module_id)
        if incident_closure_enabled(config):
            status = self.register_to_hook(module_id, STATUS_HOOK, run_asynchronously=True)
            if status.is_failure():
                raise RuntimeError('Unable to register MaxPatrol incident closure hook')
        else:
            self.deregister_from_hook(module_id, STATUS_HOOK)
            db.session.commit()

    def hooks_handler(self, hook_name, hook_ui_name, data):
        from app.business.maxpatrol import close_linked_incident

        if hook_name == STATUS_HOOK:
            for alert in data:
                close_linked_incident(alert)
        return IIStatus(I2CodeSuccess, 'MaxPatrol status hook completed', data=data)
