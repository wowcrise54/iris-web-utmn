import { afterEach, describe, expect, it, vi } from 'vitest';
import { createRelationshipCache, GRAPH_TTL } from '../alert-relationships';

const params = { open_alerts: true, days_back: 2, number_of_nodes: 10 };
const graph = { nodes: [], edges: [] };
afterEach(() => {
	vi.useRealTimers();
});

describe('shared relationship requests', () => {
	it('coalesces sidebar and graph, then reuses results across minute refreshes', async () => {
		vi.useFakeTimers();
		const cache = createRelationshipCache();
		const request = vi.fn(async () => graph);
		const read = () => cache.read('12/read', 51, params, undefined, request);
		await Promise.all([read(), read()]);
		for (let i = 0; i < 9; i++) {
			vi.advanceTimersByTime(60_000);
			expect(await read()).toBe(graph);
		}
		expect(request).toHaveBeenCalledTimes(1);
		vi.advanceTimersByTime(GRAPH_TTL - 9 * 60_000);
		await read();
		expect(request).toHaveBeenCalledTimes(2);
	});

	it('partitions by user, access, alert and all relationship filters', async () => {
		const cache = createRelationshipCache();
		const request = vi.fn(async () => graph);
		for (const scope of ['1/read', '2/read', '2/admin']) {
			for (const id of [1, 2]) {
				await cache.read(scope, id, params, undefined, request);
				await cache.read(scope, id, { ...params, days_back: 3 }, undefined, request);
				await cache.read(scope, id, { ...params, open_cases: false }, undefined, request);
			}
		}
		expect(request).toHaveBeenCalledTimes(18);
	});

	it('aborts the transport when the last subscriber leaves and ignores a late answer', async () => {
		const cache = createRelationshipCache();
		const a = new AbortController();
		const b = new AbortController();
		let resolve!: (value: typeof graph) => void;
		const request = vi.fn(
			(_signal: AbortSignal) =>
				new Promise<typeof graph>((r) => {
					resolve = r;
				})
		);
		const one = cache.read('u', 42, params, a.signal, request);
		const two = cache.read('u', 42, params, b.signal, request);
		a.abort();
		expect(await one).toBeNull();
		expect(request.mock.calls[0][0].aborted).toBe(false);
		b.abort();
		expect(request.mock.calls[0][0].aborted).toBe(true);
		resolve(graph);
		expect(await two).toBeNull();
		const next = vi.fn(async () => graph);
		await cache.read('u', 42, params, undefined, next);
		expect(next).toHaveBeenCalledOnce();
	});

	it('never caches errors, failed authorisation, or a request invalidated mid-flight', async () => {
		const cache = createRelationshipCache();
		const read = (load: () => Promise<typeof graph | null>) =>
			cache.read('u', 1, {}, undefined, load);
		await read(async () => null);
		await read(async () => {
			throw new Error('offline');
		});
		const pending = read(async () => graph);
		cache.clear();
		expect(await pending).toBeNull();
		const load = vi.fn(async () => graph);
		expect(await read(load)).toBe(graph);
		cache.clear();
		await read(load);
		expect(load).toHaveBeenCalledTimes(2);
	});
});
