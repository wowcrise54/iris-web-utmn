"""Batch escalation creates a new case but historically sets status to Merged."""
from sqlalchemy import text


def stamp_batch_escalation(session, alert_ids):
    session.execute(text("""
        UPDATE alerts SET closed_or_escalated_at = timezone('UTC', statement_timestamp())
        WHERE alert_id = ANY(CAST(:ids AS bigint[])) AND closed_or_escalated_at IS NULL
    """), {'ids': sorted(set(alert_ids))})
