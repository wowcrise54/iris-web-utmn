"""First response is recorded in the same transaction as the analyst action."""
from sqlalchemy import text


def stamp_response(session, alert_id, user_id, status_id=None):
    # The conditional update serializes simultaneous responses. A rollback
    # leaves the next analyst free to claim the first response.
    return session.execute(text("""
        UPDATE alerts SET first_response_at = timezone('UTC', statement_timestamp())
        WHERE alert_id = :alert AND response_tracked AND first_response_at IS NULL
          AND EXISTS (SELECT 1 FROM "user" WHERE id = :actor
                      AND active AND is_service_account IS NOT TRUE)
          AND (CAST(:status AS bigint) IS NULL OR EXISTS (
              SELECT 1 FROM alert_status WHERE status_id = :status
              AND status_name IN ('In progress', 'Pending', 'Closed', 'Merged', 'Escalated')
          ))
        RETURNING first_response_at
    """), dict(alert=alert_id, actor=user_id, status=status_id)).scalar_one_or_none()
