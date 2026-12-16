import logging
from datetime import datetime, timedelta, timezone

from app import celery
from app.business.case_chat import sum_tokens_today
from app.business.server_settings import get_srv_settings
from app.db import db
from app.models.alerts import Alert, AlertAnalysis
from app.models.chatbot_policy import ChatbotPolicy
from app.iris_engine.llm.alert_score import SYSTEM, evidence, parse_result
from app.iris_engine.llm.client import get_llm_provider, load_config
from app.iris_engine.llm.providers.base import ChatMessage, Error, MessageEnd, TextDelta
from app.iris_engine.llm.redaction import redact_text

log = logging.getLogger(__name__)


def assess(alert):
    settings = get_srv_settings()
    if not settings.chatbot_enabled or not settings.chatbot_auto_alerts:
        return dict(state='cancelled')
    payload, coverage, reason = evidence(alert)
    if not payload:
        return dict(state='unknown', coverage=coverage, reason=reason)
    policy_id = alert.customer.chatbot_policy_id
    policy = db.session.get(ChatbotPolicy, policy_id) if policy_id else None
    if policy_id and not policy:
        raise ValueError('Missing customer policy')
    cfg = load_config(policy=policy)
    if cfg.daily_token_budget_org and sum_tokens_today() >= cfg.daily_token_budget_org:
        return dict(state='budget', coverage=coverage)
    payload = redact_text(payload, redact_ips=cfg.redact_ips,
                          redact_emails=cfg.redact_emails, redact_hashes=cfg.redact_hashes)
    db.session.commit()
    result = dict(state='failed', coverage=coverage, model=f'{cfg.provider} / {cfg.model}')
    chunks = []
    for event in get_llm_provider(cfg).stream_completion(
            system=SYSTEM, model=cfg.model, tools=[], max_tokens=min(cfg.max_output_tokens or 1024, 1024),
            messages=[ChatMessage(role='user', content=[dict(type='text', text=payload)])]):
        if isinstance(event, Error):
            break
        if isinstance(event, TextDelta):
            chunks.append(event.text)
        if isinstance(event, MessageEnd):
            result['tokens'] = (event.prompt_tokens or 0) + (event.completion_tokens or 0)
            if event.stop_reason in ('end_turn', 'stop'):
                try:
                    tp, reason = parse_result(''.join(chunks))
                    result.update(tp=tp, reason=reason, state='done' if tp is not None else 'unknown')
                except (ValueError, KeyError, TypeError):
                    pass
            break
    return result


@celery.task(name='iris.yuki.alert', soft_time_limit=150, time_limit=180)
def process_alert():
    now = datetime.now(timezone.utc)
    AlertAnalysis.query.filter(AlertAnalysis.state == 'running',
                               AlertAnalysis.updated < now - timedelta(minutes=5)).update(
        dict(state='failed', updated=now), synchronize_session=False)
    job = AlertAnalysis.query.filter_by(state='queued').order_by(
        AlertAnalysis.id).with_for_update(skip_locked=True).first()
    if not job:
        db.session.commit()
        return
    identifier, alert_id = job.id, job.alert_id
    job.state, job.updated = 'running', now
    db.session.commit()
    try:
        result = assess(db.session.get(Alert, alert_id))
    except Exception as exc:
        db.session.rollback()
        log.warning('Yuki alert analysis %s failed (%s)', identifier, type(exc).__name__)
        result = dict(state='failed')
    AlertAnalysis.query.filter_by(id=identifier, state='running').update(
        dict(**result, updated=datetime.now(timezone.utc)), synchronize_session=False)
    db.session.commit()


celery.conf.beat_schedule['yuki-alert'] = {
    'task': 'iris.yuki.alert', 'schedule': 10.0, 'options': {'expires': 10}}
