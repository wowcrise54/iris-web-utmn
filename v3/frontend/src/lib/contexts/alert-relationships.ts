import type { GetRelatedAlertsParams, RelatedAlert } from '$lib/services/alerts.service';

// Bound both the amount of retained data and the lifetime of relationships
// changed elsewhere (another user, importer, or a moving lookback window).
export const GRAPH_TTL = 10 * 60_000;
const MAX_GRAPHS = 64;

type Pending = {
	controller: AbortController;
	result: Promise<RelatedAlert | null>;
	readers: number;
};

/** Owned by one authenticated app layout. Never persisted or shared between tabs. */
export function createRelationshipCache() {
	const ready = new Map<string, { graph: RelatedAlert; expires: number }>();
	const pending = new Map<string, Pending>();

	function clear() {
		ready.clear();
		for (const entry of pending.values()) entry.controller.abort();
		pending.clear();
	}

	function read(
		scope: string,
		id: number,
		p: GetRelatedAlertsParams,
		signal: AbortSignal | undefined,
		fetchGraph: (signal: AbortSignal) => Promise<RelatedAlert | null>
	): Promise<RelatedAlert | null> {
		if (signal?.aborted) return Promise.resolve(null);
		const key = JSON.stringify([
			scope,
			id,
			p.open_alerts,
			p.closed_alerts,
			p.open_cases,
			p.closed_cases,
			p.number_of_nodes,
			p.days_back
		]);
		const hit = ready.get(key);
		if (hit && hit.expires > Date.now()) return Promise.resolve(hit.graph);
		ready.delete(key);
		let entry = pending.get(key);
		if (!entry) {
			const controller = new AbortController();
			const result = fetchGraph(controller.signal)
				.then((graph) => {
					if (controller.signal.aborted) return null;
					if (graph) {
						if (ready.size >= MAX_GRAPHS) ready.delete(ready.keys().next().value!);
						ready.set(key, { graph, expires: Date.now() + GRAPH_TTL });
					}
					return graph;
				})
				.catch(() => null)
				.finally(() => {
					if (pending.get(key)?.controller === controller) pending.delete(key);
				});
			entry = { controller, result, readers: 0 };
			pending.set(key, entry);
		}
		const shared = entry;
		shared.readers++;
		return new Promise((resolve) => {
			let done = false;
			function finish(value: RelatedAlert | null) {
				if (done) return;
				done = true;
				signal?.removeEventListener('abort', cancel);
				shared.readers--;
				if (!shared.readers && pending.get(key) === shared) {
					pending.delete(key);
					shared.controller.abort();
				}
				resolve(value);
			}
			const cancel = () => finish(null);
			signal?.addEventListener('abort', cancel, { once: true });
			void shared.result.then(finish);
		});
	}

	function expire() {
		const now = Date.now();
		let expired = false;
		for (const [key, value] of ready) {
			if (value.expires > now) continue;
			ready.delete(key);
			expired = true;
		}
		return expired;
	}

	return { read, clear, expire };
}
