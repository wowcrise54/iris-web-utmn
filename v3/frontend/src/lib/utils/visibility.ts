import { readable } from 'svelte/store';

export const documentVisible = readable(true, (set) => {
	if (typeof document === 'undefined') return;
	const update = () => set(!document.hidden);
	update();
	document.addEventListener('visibilitychange', update);
	return () => document.removeEventListener('visibilitychange', update);
});

/** Svelte action. A zero-sized or CSS-hidden element is not a visible consumer. */
export function inViewport(node: HTMLElement, changed: (visible: boolean) => void) {
	if (typeof IntersectionObserver === 'undefined') {
		changed(true);
		return { destroy: () => changed(false) };
	}
	const observer = new IntersectionObserver(
		(entries) => {
			const last = entries[entries.length - 1];
			if (last) changed(last.isIntersecting && last.intersectionRatio > 0);
		},
		{ threshold: [0, 0.00001] }
	);
	observer.observe(node);
	return {
		destroy() {
			observer.disconnect();
			changed(false);
		}
	};
}

/** Keep the remaining interval across short tab switches. Catch up at most once. */
export function pollWhileVisible(
	run: () => void | Promise<void>,
	interval: number,
	immediate = false
) {
	let due = Date.now() + (immediate ? 0 : interval);
	let timer: ReturnType<typeof setTimeout>;
	let disposed = false;
	let busy = false;
	function schedule() {
		clearTimeout(timer);
		if (disposed || document.hidden || busy) return;
		const wait = due - Date.now();
		if (wait > 0) timer = setTimeout(schedule, wait);
		else void tick();
	}
	async function tick() {
		busy = true;
		try {
			await run();
		} finally {
			busy = false;
			due = Date.now() + interval;
			schedule();
		}
	}
	document.addEventListener('visibilitychange', schedule);
	schedule();
	return () => {
		disposed = true;
		clearTimeout(timer);
		document.removeEventListener('visibilitychange', schedule);
	};
}
