import { writable, get } from 'svelte/store';
import { pollWhileVisible } from '$lib/utils/visibility';
import { DashboardService, type DashboardReviewRow } from '$lib/services/dashboard.service';

const POLL_INTERVAL_MS = 60_000;

export interface ReviewsState {
	items: DashboardReviewRow[];
	loading: boolean;
}

const initialState: ReviewsState = { items: [], loading: false };

function createReviewsStore() {
	const { subscribe, update, set } = writable<ReviewsState>(initialState);
	let stopPolling: (() => void) | undefined;
	let etag: string | undefined;
	let active: AbortController | undefined;

	async function load() {
		if (active) return;
		active = new AbortController();
		const { signal } = active;
		if (!etag) update((s) => ({ ...s, loading: true }));
		try {
			const res = await DashboardService.listReviews({
				signal,
				headers: etag ? { 'If-None-Match': etag } : undefined
			});
			if (signal.aborted || res.status === 304) return;
			if (res.ok && Array.isArray(res.data)) {
				etag = res.headers?.get('etag') ?? undefined;
				set({ items: res.data, loading: false });
			} else if (res.status === 401 || res.status === 403) {
				etag = undefined;
				set(initialState);
			} else {
				update((s) => ({ ...s, loading: false }));
			}
		} finally {
			if (!signal.aborted) active = undefined;
		}
	}

	function start() {
		stopPolling ??= pollWhileVisible(load, POLL_INTERVAL_MS, true);
	}

	function stop() {
		stopPolling?.();
		stopPolling = undefined;
		active?.abort();
		active = undefined;
		etag = undefined;
		set(initialState);
	}

	function count(): number {
		return get({ subscribe }).items.length;
	}

	return { subscribe, load, start, stop, count };
}

export const reviews = createReviewsStore();

// Legacy writables kept for the existing user-current-reviews-table component.
export const reviewsStore = { subscribe: reviews.subscribe };
export const isLoadingReviewsStore = {
	subscribe: (run: (v: boolean) => void) => reviews.subscribe((s) => run(s.loading))
};
