import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest

APP = Path(__file__).parents[2] / 'source/app'


def load(path):
    spec = importlib.util.spec_from_file_location('assessment_' + Path(path).stem, APP / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


score = load('iris_engine/llm/alert_score.py')


@pytest.mark.parametrize('bad', ['-1', '101', 'true', '"90"', '0.5', 'NaN'])
def test_reject_invalid_percentage(bad):
    with pytest.raises(ValueError):
        score.parse_result('{"tp":' + bad + ', "reason":"evidence"}')


def test_scores_and_abstention():
    assert score.parse_result('{"tp":0,"reason":"example"}') == (0, 'example')
    assert score.parse_result('{"tp":null,"reason":"missing"}') == (None, 'missing')
    assert score.parse_result('```json\n{"tp":100,"reason":"event 1"}\n```') == (100, 'event 1')


def test_incomplete_and_bounded_events():
    alert = SimpleNamespace(alert_title='a', alert_description='', assets=[], iocs=[])
    for data in [None, {'events': []}, {'event_storage': {'archived_only': True}},
                 {'events': [], 'event_collection': {'errors': ['failure']}}]:
        alert.alert_source_content = data
        payload, coverage, reason = score.evidence(alert)
        assert payload is None and coverage['received'] == 0 and reason
    alert.alert_source_content = {'events': ['x' * 30000]}
    result, coverage, _ = score.evidence(alert)
    assert coverage['truncated'] and len(result) < 20200


@pytest.mark.parametrize('collection,total,partial', [
    ({'complete': False, 'missing_uuids': ['a', 'b', 'A'], 'event_count': 1}, 3, True),
    ({'complete': False}, None, True),
    ({'complete': True}, 1, False),
    ({'errors': ['failure'], 'missing_uuids': ['a']}, None, True),
    ({'total_count': 50}, 50, True),
])
def test_collection_counts(collection, total, partial):
    alert = SimpleNamespace(alert_title='a', alert_description='', assets=[], iocs=[],
                            alert_source_content={'events': ['example'], 'event_collection': collection})
    payload, coverage, reason = score.evidence(alert)
    assert 'example' in payload and reason is None
    assert coverage == dict(received=1, total=total, partial=partial, truncated=False)


def test_worker_uses_customer_policy_redaction_and_no_tools():
    import ast
    from unittest.mock import Mock
    tree = ast.parse((APP / 'iris_engine/llm/alert_tasks.py').read_text(encoding='utf8'))
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'assess']
    base = load('iris_engine/llm/providers/base.py')
    provider = Mock()
    provider.stream_completion.return_value = iter([
        base.TextDelta('{"tp":93,"reason":"event 0"}'),
        base.MessageEnd('end_turn', prompt_tokens=15, completion_tokens=8)])
    cfg = SimpleNamespace(provider='fake', model='test', daily_token_budget_org=100,
                          max_output_tokens=500, redact_ips=True, redact_emails=True, redact_hashes=True)
    settings = SimpleNamespace(chatbot_enabled=True, chatbot_auto_alerts=True)
    scope = vars(score).copy()
    scope.update(vars(base))
    scope.update(get_srv_settings=lambda: settings, db=Mock(), ChatbotPolicy=object,
                 load_config=Mock(return_value=cfg), sum_tokens_today=lambda: 0,
                 get_llm_provider=lambda config: provider,
                 redact_text=load('iris_engine/llm/redaction.py').redact_text)
    exec(compile(tree, 'alert_tasks', 'exec'), scope)
    alert = SimpleNamespace(alert_title='a', alert_description='', assets=[], iocs=[],
                            customer=SimpleNamespace(chatbot_policy_id=7),
                            alert_source_content={'events': ['10.0.0.1'],
                                'event_collection': {'complete': False, 'missing_uuids': ['b']}})
    result = scope['assess'](alert)
    assert result.pop('coverage') == dict(received=1, total=2, partial=True, truncated=False)
    assert result == dict(state='done', model='fake / test', tp=93, tokens=23, reason='event 0')
    scope['load_config'].assert_called_once_with(policy=scope['db'].session.get.return_value)
    args = provider.stream_completion.call_args.kwargs
    assert args['max_tokens'] is None
    assert args['tools'] == [] and '10.0.0.1' not in str(args['messages'])
    cfg.daily_token_budget_org = 10
    scope['sum_tokens_today'] = lambda: 10
    assert scope['assess'](alert)['state'] == 'budget'
    settings.chatbot_auto_alerts = False
    assert scope['assess'](alert)['state'] == 'cancelled'
    provider.stream_completion.assert_called_once()
    settings.chatbot_auto_alerts = True
    cfg.daily_token_budget_org = 100
    provider.stream_completion.return_value = iter([
        base.TextDelta('{"tp":null,"reason":"Missing process name in event 0"}'),
        base.MessageEnd('end_turn')])
    result = scope['assess'](alert)
    assert result['state'] == 'unknown' and result['reason'] == 'Missing process name in event 0'
    alert.alert_source_content = {'events': [], 'event_collection': {'missing_uuids': ['b']}}
    result = scope['assess'](alert)
    assert result['state'] == 'unknown' and result['reason'] and result['coverage']['total'] == 1
    assert provider.stream_completion.call_count == 2
