"""Round-robin assignment within the caller's alert creation transaction."""
from sqlalchemy import text

from app.models.authorization import Permissions


def assignment_candidates(session, user_ids=None, customer_id=None):
    """Combine permissions across groups, matching IRIS alert visibility."""
    rows = session.execute(text("""
        SELECT u.id, u.name, u."user" AS login
        FROM "user" u
        JOIN user_group ug ON ug.user_id = u.id
        JOIN groups g ON g.group_id = ug.group_id
        WHERE u.active AND u.is_service_account IS NOT TRUE
          AND (CAST(:ids AS bigint[]) IS NULL OR u.id = ANY(CAST(:ids AS bigint[])))
        GROUP BY u.id, u.name, u."user"
        HAVING (bit_or(g.group_permissions) & :required) = :required
           AND ((bit_or(g.group_permissions) & :admin) = :admin OR EXISTS (
               SELECT 1 FROM user_client uc WHERE uc.user_id = u.id
               AND (CAST(:customer AS bigint) IS NULL OR uc.client_id = :customer)
           ))
        ORDER BY u.id
    """), dict(ids=user_ids, customer=customer_id,
               required=Permissions.alerts_read.value | Permissions.alerts_write.value,
               admin=Permissions.server_administrator.value))
    return [dict(row) for row in rows.mappings()]


def assign_new_alert(session, alert):
    if (alert.alert_owner_id is not None or alert.owner is not None
            or alert.alert_resolution_status_id is not None or alert.alert_customer_id is None):
        return

    # Lock only an enabled queue. Concurrent workers read the previous
    # winner after commit, and a failed insert rolls the cursor back too.
    queue = session.execute(text("""
        SELECT s.id, s.alert_assignment_users, s.alert_assignment_last_id,
               CASE WHEN incoming.status_name IN ('New', 'Unspecified')
                    THEN assigned.status_id ELSE incoming.status_id END AS status_id
        FROM server_settings s
        JOIN alert_status assigned ON assigned.status_name = 'Assigned'
        JOIN alert_status incoming ON incoming.status_id = :status
        WHERE json_array_length(s.alert_assignment_users) > 0
          AND incoming.status_name IN ('New', 'Unspecified', 'Assigned', 'Pending', 'In progress')
        LIMIT 1 FOR UPDATE OF s
    """), dict(status=alert.alert_status_id)).first()
    if not queue:
        return

    members = queue.alert_assignment_users
    eligible = {u['id'] for u in assignment_candidates(session, members, alert.alert_customer_id)}
    last = queue.alert_assignment_last_id
    start = members.index(last) + 1 if last in members else 0
    for user_id in members[start:] + members[:start]:
        if user_id in eligible:
            session.execute(text("""
                UPDATE server_settings SET alert_assignment_last_id = :winner WHERE id = :id
            """), dict(winner=user_id, id=queue.id))
            alert.alert_owner_id = user_id
            alert.alert_status_id = queue.status_id
            return user_id
