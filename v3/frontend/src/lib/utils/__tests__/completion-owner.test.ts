import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import CompletionOwnerSelect from '../../../routes/(app)/dashboards/[uuid]/CompletionOwnerSelect.svelte';

vi.mock('svelte', async () => {
	const clientEntry = '../../../../node_modules/svelte/src/index-client.js';
	return import(clientEntry) as Promise<typeof import('svelte')>;
});

afterEach(cleanup);

describe('response time owner selection', () => {
	it('uses numeric user IDs and clears the filter when all employees are selected', async () => {
		const onChange = vi.fn();
		const owners = [{ id: 11, label: 'Alex (@alex)' }, { id: 12, label: 'Alex (@alex2)' }];
		const view = render(CompletionOwnerSelect, { owners, value: 11, onChange });
		const input = screen.getByRole('combobox') as HTMLSelectElement;
		expect(input.value).toBe('11');
		await fireEvent.change(input, { target: { value: '12' } });
		expect(onChange).toHaveBeenLastCalledWith(12);
		await view.rerender({ value: 12 });
		await fireEvent.change(input, { target: { value: '' } });
		expect(onChange).toHaveBeenLastCalledWith(undefined);
	});

	it('preserves a pinned owner when that user is no longer visible', () => {
		render(CompletionOwnerSelect, { owners: [], value: 22, onChange: vi.fn() });
		expect((screen.getByRole('combobox') as HTMLSelectElement).value).toBe('22');
		expect(screen.getByText('#22')).toBeTruthy();
	});
});
