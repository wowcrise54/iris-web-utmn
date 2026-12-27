import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, expect, it, vi } from 'vitest';
import { page } from '$app/state';
import Dashboard from '../../../routes/(app)/dashboards/[uuid]/+page.svelte';

vi.mock('svelte', async () => {
	const entry = '../../../../node_modules/svelte/src/index-client.js';
	return import(entry) as Promise<typeof import('svelte')>;
});
vi.mock('$app/state', async () => {
	const entry = '../../../../node_modules/svelte/src/reactivity/index-client.js';
	const { SvelteMap } = (await import(entry)) as typeof import('svelte/reactivity');
	const id = new SvelteMap([['uuid', 'a']]);
	return {
		page: {
			params: {
				get uuid() {
					return id.get('uuid')!;
				},
				set uuid(value: string) {
					id.set('uuid', value);
				}
			}
		}
	};
});
const api = vi.hoisted(() => ({ get: vi.fn(), render: vi.fn() }));
vi.mock('$lib/services/custom-dashboards.service', async (original) => ({
	...(await original<typeof import('$lib/services/custom-dashboards.service')>()),
	CustomDashboardsService: api
}));

const detail = (id: string) => ({
	ok: true,
	data: { dashboard_uuid: id, name: 'Board ' + id, definition: { name: id } }
});
const success = { ok: true, data: { widgets: [], sections: [] } };

afterEach(() => {
	cleanup();
	page.params.uuid = 'a';
	vi.resetAllMocks();
});

it('ignores a late definition after navigation', async () => {
	let finish!: (value: ReturnType<typeof detail>) => void;
	api.get
		.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
		.mockResolvedValueOnce(detail('b'));
	api.render.mockResolvedValue(success);
	render(Dashboard);
	await waitFor(() => expect(api.get).toHaveBeenCalledTimes(1));
	page.params.uuid = 'b';
	await screen.findByText('Board b');
	finish(detail('a'));
	await Promise.resolve();
	expect(api.get.mock.calls[0][1].signal.aborted).toBe(true);
	expect(api.render).toHaveBeenCalledTimes(1);
	expect(api.render.mock.calls[0].slice(0, 2)).toEqual([
		'b',
		expect.objectContaining({ definition: { name: 'b' } })
	]);
});

it('clears a stale error after a successful retry', async () => {
	api.get.mockResolvedValue(detail('a'));
	api.render
		.mockResolvedValueOnce({ ok: false, error: { message: 'Temporary failure' } })
		.mockResolvedValue(success);
	render(Dashboard);
	await screen.findByText('Temporary failure');
	await fireEvent.click(screen.getByText('Apply'));
	await waitFor(() => expect(screen.queryByText('Temporary failure')).toBeNull());
	expect(api.render).toHaveBeenCalledTimes(2);
});

it('ignores a late render failure after a newer filter request succeeds', async () => {
	let finish!: (value: { ok: false; error: { message: string } }) => void;
	api.get.mockResolvedValue(detail('a'));
	api.render
		.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
		.mockResolvedValue(success);
	render(Dashboard);
	await screen.findByText('Board a');
	await fireEvent.click(screen.getByText('Apply'));
	await waitFor(() => expect(api.render).toHaveBeenCalledTimes(2));
	expect(api.render.mock.calls[0][2].signal.aborted).toBe(true);
	finish({ ok: false, error: { message: 'Old request' } });
	await Promise.resolve();
	expect(screen.queryByText('Old request')).toBeNull();
});
