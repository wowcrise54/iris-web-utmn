from pathlib import Path
import sys
from unittest.mock import Mock

import pytest
from requests import Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))

from iris_maxpatrol_module.collector import Client, Config, SIEMError


@pytest.mark.parametrize('status', [204, 403, 202])
def test_close_incident_requires_a_completed_transition(status):
    response = Response()
    response.status_code = status
    response._content = b''
    session = Mock()
    session.request.return_value = response
    client = Client(Config.from_values({
        'siem_url': 'https://siem.example.org', 'api_token': 'test-token',
    }), session)

    if status == 204:
        client.close_incident('siem-incident', 42)
    else:
        with pytest.raises(SIEMError):
            client.close_incident('siem-incident', 42)

    assert session.request.call_args.args == (
        'PUT', 'https://siem.example.org/api/incidents/siem-incident/transitions',
    )
    assert session.request.call_args.kwargs['json'] == {
        'id': 'Closed', 'measures': '', 'message': 'Closed in IRIS (alert #42)',
    }
    assert session.request.call_args.kwargs['allow_redirects'] is False
