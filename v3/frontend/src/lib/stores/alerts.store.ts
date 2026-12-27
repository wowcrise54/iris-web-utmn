import type { Alert } from '$lib/types/resources/alert';
import { writable } from 'svelte/store';

export const alertsStore = createAlertStore();
export const isLoadingAlertsStore = writable(true);

type AlertStore = {
	alerts: Alert[];
	selected: Alert | null;
};

function createAlertStore() {
	const store = writable<AlertStore>({ alerts: [], selected: null });

	return {
		subscribe: store.subscribe,
		set: (alerts: Alert[]) => {
			store.update((store) => ({ ...store, alerts }));
		},
		setAlert: (id: number) => {
			store.update((store) => ({
				...store,
				selected: store.alerts.find((alert) => alert.alert_id === id) || null
			}));
		}
	};
}
