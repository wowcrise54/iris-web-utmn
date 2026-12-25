"""Qualifying actions on an alert, excluding ingestion and background automation."""
from app.auth_login import current_user
from app.datamgmt.alerts.first_response import stamp_response
from app.db import db
from app.web import g, has_request_context, request


def record_response(alert, status_id=None):
    if not has_request_context() or alert.first_response_at is not None or not alert.response_tracked:
        return
    if getattr(g, 'api_key_row', None) is not None or request.headers.get('X-IRIS-AUTH'):
        return
    user_id = getattr(g, 'auth_token_user_id', None)
    if user_id is None:
        # Legacy API keys may authenticate as a normal user.
        if request.headers.get('Authorization'):
            return
        user_id = getattr(current_user, 'id', None)
    if user_id:
        timestamp = stamp_response(db.session, alert.alert_id, user_id, status_id)
        if timestamp is not None:
            alert.first_response_at = timestamp


def record_alert_edit(before, after):
    if ((after.alert_resolution_status_id is not None
         and before.alert_resolution_status_id != after.alert_resolution_status_id)
            or ((after.alert_note or '').strip() and before.alert_note != after.alert_note)):
        record_response(after)
    elif after.alert_status_id is not None and before.alert_status_id != after.alert_status_id:
        record_response(after, after.alert_status_id)
