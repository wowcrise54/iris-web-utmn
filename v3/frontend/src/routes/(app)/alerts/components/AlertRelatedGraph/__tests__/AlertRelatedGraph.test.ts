/**
 * #1162: the split view keeps the graph mounted while another alert is
 * selected, and the previous alert's relationships, answered late, were
 * drawn under the new one.
 */

import { describe, expect, it, vi } from 'vitest';

const { svelteClient } = vi.hoisted(() => ({
	svelteClient: '/node_modules/svelte/src/index-client.js'
}));

// The unit-test run resolves `svelte` to its server build, which cannot
// mount components. Swap in the client build for this file.
vi.mock('svelte', async () => await import(/* @vite-ignore */ svelteClient));

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));

// No canvas in jsdom. A Svelte 5 component is a function: this one
// renders nothing.
vi.mock('$lib/components/common/CytoscapeGraph', async (importOriginal) => ({
	...(await importOriginal<typeof import('$lib/components/common/CytoscapeGraph')>()),
	CytoscapeGraph: () => {}
}));

const { render, screen } = await import('@testing-library/svelte');
const { tick } = await import('svelte');
const { ALERTS_CTX } = await import('$lib/contexts/alerts.context.svelte');
const { default: AlertRelatedGraph } = await import('../AlertRelatedGraph.svelte');

const settle = async () => {
	for (let i = 0; i < 5; i++) await tick();
};

const relatedTo = (alertId: number) => ({
	nodes: [{ id: `alert_${alertId + 100}`, label: `Alert ${alertId + 100}`, group: 'alert' }],
	edges: []
});

describe('AlertRelatedGraph', () => {
	it('waits for the canvas, then cancels work when it leaves the viewport', async () => {
		let visibility!: (shown: boolean) => void;
		vi.stubGlobal('IntersectionObserver', class {
			constructor(callback: (entries: Partial<IntersectionObserverEntry>[]) => void) {
				visibility = (shown) => callback([{ isIntersecting: shown, intersectionRatio: shown ? 1 : 0 }]);
			}
			observe() {}
			disconnect() {}
		});
		try {
			const getRelatedAlerts = vi.fn((_id, _filters, _options) => new Promise(() => {}));
			const { unmount } = render(AlertRelatedGraph, {
				props: { alertId: 7 }, context: new Map([[ALERTS_CTX, { getRelatedAlerts }]])
			});
			await settle();
			expect(getRelatedAlerts).not.toHaveBeenCalled();
			visibility(true);
			await settle();
			expect(getRelatedAlerts).toHaveBeenCalledTimes(1);
			const [, params, options] = getRelatedAlerts.mock.calls[0];
			expect(params).toMatchObject({ number_of_nodes: 10, days_back: 2 });
			visibility(false);
			await settle();
			expect(options.signal.aborted).toBe(true);
			unmount();
		} finally {
			vi.unstubAllGlobals();
		}
	});

	it('drops the relationships of the previous alert answered after a switch', async () => {
		const answers: Record<number, (graph: unknown) => void> = {};
		const getRelatedAlerts = vi.fn(
			(alertId: number) => new Promise((resolve) => (answers[alertId] = resolve))
		);
		const { rerender } = render(AlertRelatedGraph, {
			props: { alertId: 15 },
			context: new Map([[ALERTS_CTX, { getRelatedAlerts }]])
		});
		await settle();
		await rerender({ alertId: 18 });
		await settle();

		answers[18]({ nodes: [], edges: [] });
		await screen.findByText('No related entities found.');
		answers[15](relatedTo(15));
		await settle();

		expect(screen.getByText('No related entities found.')).toBeTruthy();
	});
});
