import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { USER_CTX } from '$lib/contexts/user-context.context.svelte';
import Dashboards from '../../../routes/(app)/dashboards/+page.svelte';

vi.mock('svelte', async () => {
	const clientEntry = '../../../../node_modules/svelte/src/index-client.js';
	return import(clientEntry) as Promise<typeof import('svelte')>;
});
const remove = vi.hoisted(() => vi.fn());
vi.mock('$lib/services/custom-dashboards.service', () => ({
	CustomDashboardsService: {
		list: async () => ({
			ok: true,
			data: [
				{ name: 'Mine', dashboard_uuid: 'a', owner_id: 1 },
				{ name: 'Other', dashboard_uuid: 'b', owner_id: 2, is_shared: true },
				{ name: 'Built-in', dashboard_uuid: 'c', owner_id: 1, is_system: true }
			]
		}),
		delete: remove
	}
}));
vi.mock('$lib/components/ui/toast', () => ({ toast: vi.fn() }));

afterEach(() => {
	cleanup();
	vi.restoreAllMocks();
	remove.mockReset();
});

async function show(write: boolean) {
	const can = (permission: string) => write && permission === 'custom_dashboards_write';
	render(Dashboards, { context: new Map([[USER_CTX, { ctx: { user_id: 1 }, can }]]) });
	await screen.findByText('Mine');
}

it('hides deletion without write access', async () => {
	await show(false);
	expect(screen.queryByRole('button', { name: /Delete/ })).toBeNull();
});

it('only removes an owned dashboard after confirmation and API success', async () => {
	await show(true);
	const button = screen.getByRole('button', { name: /Delete/ });
	expect(button.closest('a')).toBeNull();
	const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true);
	await fireEvent.click(button);
	expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Mine'));
	expect(remove).not.toHaveBeenCalled();
	remove.mockResolvedValueOnce({ ok: false }).mockResolvedValueOnce({ ok: true });
	await fireEvent.click(button);
	expect(screen.getByText('Mine')).toBeTruthy();
	await fireEvent.click(button);
	expect(remove).toHaveBeenCalledTimes(2);
	expect(remove).toHaveBeenLastCalledWith('a');
	await waitFor(() => expect(screen.queryByText('Mine')).toBeNull());
	expect(screen.getByText('Other')).toBeTruthy();
});
