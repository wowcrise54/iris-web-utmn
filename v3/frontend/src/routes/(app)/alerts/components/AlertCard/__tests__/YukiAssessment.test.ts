import { cleanup, render, screen } from '@testing-library/svelte';
import { afterEach, expect, it, vi } from 'vitest';
import type { Alert } from '$lib/types/resources/alert';
import YukiAssessment from '../../YukiAssessment.svelte';

vi.mock('svelte', async () => {
	const clientEntry = '../../../../../../../node_modules/svelte/src/index-client.js';
	return import(clientEntry) as Promise<typeof import('svelte')>;
});
vi.mock('$lib/services/alerts.service', () => ({ AlertService: {} }));
vi.mock('lucide-svelte', () => ({ SparklesIcon: () => {} }));
afterEach(cleanup);

it('shows the latest verdict inline and collapses earlier assessments', () => {
	const run = { id: 2, state: 'done', tp: 82, reason: 'Latest evidence', model: 'test', updated: '2026-12-17T00:00:00Z' };
	const alert = { alert_id: 1, yuki_runs: [run, { ...run, tp: 23, id: 1, reason: 'Earlier evidence' }] } as Alert;
	render(YukiAssessment, { alert });
	expect(screen.getByText('Latest evidence').closest('details')).toBeNull();
	expect(screen.getByText('TP 82% · FP 18%')).toBeTruthy();
	expect(screen.getByText('Earlier evidence').closest('details')?.open).toBe(false);
});

