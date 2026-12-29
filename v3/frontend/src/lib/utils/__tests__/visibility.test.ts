import { afterEach, expect, it, vi } from 'vitest';
import { pollWhileVisible } from '../visibility';
import { rowRange } from '../virtual-rows.svelte';

function hidden(value: boolean) {
	vi.spyOn(document, 'hidden', 'get').mockReturnValue(value);
	document.dispatchEvent(new Event('visibilitychange'));
}

afterEach(() => {
	vi.useRealTimers();
	vi.restoreAllMocks();
});

it('pauses in background, catches up once, and removes its listeners', async () => {
	vi.useFakeTimers();
	hidden(false);
	const poll = vi.fn();
	const stop = pollWhileVisible(poll, 60_000);
	await vi.advanceTimersByTimeAsync(59_000);
	hidden(true);
	await vi.advanceTimersByTimeAsync(12 * 60_000);
	expect(poll).not.toHaveBeenCalled();
	hidden(false);
	await vi.advanceTimersByTimeAsync(0);
	expect(poll).toHaveBeenCalledOnce();
	hidden(true);
	hidden(false);
	await vi.advanceTimersByTimeAsync(60_000);
	expect(poll).toHaveBeenCalledTimes(2);
	stop();
	hidden(true);
	hidden(false);
	await vi.advanceTimersByTimeAsync(60_000);
	expect(poll).toHaveBeenCalledTimes(2);
});

it('does not overlap slow requests', async () => {
	vi.useFakeTimers();
	hidden(false);
	let finish!: () => void;
	const poll = vi.fn(
		() =>
			new Promise<void>((done) => {
				finish = done;
			})
	);
	const stop = pollWhileVisible(poll, 1000, true);
	await vi.advanceTimersByTimeAsync(50_000);
	expect(poll).toHaveBeenCalledOnce();
	stop();
	finish();
	await vi.advanceTimersByTimeAsync(5000);
	expect(poll).toHaveBeenCalledOnce();
});

it('bounds a variable-height window while retaining the complete scroll extent', () => {
	const offsets = Array.from({ length: 501 }, (_, i) => i * 100 + (i > 3 ? 900 : 0));
	expect(rowRange(offsets, 500, 300, 0)).toEqual({ start: 3, end: 4, before: 300, after: 49600 });
	const range = rowRange(offsets, 20000, 800);
	expect(range.end - range.start).toBeLessThan(17);
	expect(range.before + offsets[range.end] - offsets[range.start] + range.after).toBe(50900);
	expect(rowRange(offsets, 50899, 800).end).toBe(500);
	expect(rowRange([0], 0, 800)).toEqual({ start: 0, end: 0, before: 0, after: 0 });
});
