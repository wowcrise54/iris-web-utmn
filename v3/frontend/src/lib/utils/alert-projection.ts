import type { Alert } from '$lib/types/resources/alert';

// Keep the raw event, contextual data, history, verdict explanations and
// observable objects on GET /alerts/{id}, even for an expanded-by-default list.
const fields = [
	'alert_id',
	'alert_uuid',
	'alert_title',
	'alert_creation_time',
	'alert_source',
	'alert_source_ref',
	'alert_source_event_time',
	'alert_owner_id',
	'owner',
	'alert_severity_id',
	'severity',
	'alert_status_id',
	'status',
	'alert_customer_id',
	'customer',
	'alert_classification_id',
	'classification',
	'alert_resolution_status_id',
	'resolution_status',
	'alert_tags',
	'cases',
	'clusters',
	'comments',
	'alert_investigation_flow_id',
	'investigation_flow',
	'date_update',
	'assets_count',
	'iocs_count',
	'asset_preview',
	'yuki_latest'
] satisfies (keyof Alert)[];
export const QUEUE_FIELDS = fields.join(',');
export const CARD_FIELDS = QUEUE_FIELDS + ',alert_description';

export function isQueueRow(alert: Alert) {
	return 'yuki_latest' in alert;
}

/** Repeated pages retain row identity. Invalidate on a changed membership,
 * status or observation revision, including changes to *other* graph nodes. */
export function relationshipChanges(previous: Alert[], next: Alert[]) {
	if (previous.length !== next.length) return true;
	const rows = new Map(previous.map((a) => [a.alert_id, a]));
	return next.some((row) => {
		const old = rows.get(row.alert_id);
		if (!old) return true;
		return (
			old !== row &&
			(old.date_update !== row.date_update ||
				old.alert_status_id !== row.alert_status_id ||
				old.alert_title !== row.alert_title ||
				old.alert_customer_id !== row.alert_customer_id ||
				old.iocs_count !== row.iocs_count ||
				old.assets_count !== row.assets_count ||
				old.asset_preview !== row.asset_preview ||
				String(old.cases) !== String(row.cases))
		);
	});
}
