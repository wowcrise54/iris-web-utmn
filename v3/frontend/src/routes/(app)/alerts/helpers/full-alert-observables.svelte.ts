import { untrack } from 'svelte';
import { fromStore } from 'svelte/store';
import { documentVisible } from '$lib/utils/visibility';
import { isQueueRow } from '$lib/utils/alert-projection';
import { AlertService } from '$lib/services/alerts.service';
import type { Alert } from '$lib/types/resources/alert';
import { hasPartialObservables } from './alert-observables';

/** Hydrate only an open queue row. Keep supporting older summary responses
 * where the only missing fields are the tail of the IOC / asset arrays. */
export const fullAlertObservables = (
	getAlert: () => Alert | undefined,
	delayMs = 0,
	enabled: () => boolean = () => true
) => {
	const visible = fromStore(documentVisible);
	let loaded = $state<Alert | null>(null);
	let loadedFor = $state.raw<Alert | undefined>();
	let failedFor = $state.raw<Alert | undefined>();
	let retry = $state(0);
	const row = $derived(getAlert());
	const needsDetail = $derived(row != null && (isQueueRow(row) || hasPartialObservables(row)));

	$effect(() => {
		const alert = row;
		void retry;
		if (!alert || !needsDetail) {
			loaded = null;
			loadedFor = undefined;
			failedFor = undefined;
			return;
		}
		if (untrack(() => loadedFor) === alert || !visible.current || !enabled()) return;
		const controller = new AbortController();
		const { signal } = controller;
		failedFor = undefined;
		const timer = setTimeout(async () => {
			try {
				const response = await AlertService.get(alert.alert_id, { signal });
				if (signal.aborted) return;
				if (
					response.ok &&
					!response.error &&
					response.data &&
					typeof response.data !== 'string' &&
					response.data.alert_id === alert.alert_id
				) {
					loaded = response.data;
					loadedFor = alert;
				} else {
					failedFor = alert;
				}
			} catch {
				if (!signal.aborted) failedFor = alert;
			}
		}, delayMs);
		return () => {
			controller.abort();
			clearTimeout(timer);
		};
	});

	return {
		get pending() {
			return needsDetail && loadedFor !== row && failedFor !== row;
		},
		get failed() {
			return needsDetail && failedFor === row;
		},
		retry() {
			retry++;
		},
		get alert(): Alert | undefined {
			if (!row || loadedFor !== row || !loaded || !needsDetail) return row;
			if (isQueueRow(row)) return loaded;
			return { ...row, assets: loaded.assets, iocs: loaded.iocs };
		}
	};
};
