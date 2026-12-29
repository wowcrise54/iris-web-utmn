export function rowRange(offsets: number[], top: number, height: number, overscan = 3) {
	const count = offsets.length - 1;
	const index = (point: number) => {
		let low = 0;
		let high = count;
		while (low < high) {
			const mid = (low + high) >>> 1;
			if (offsets[mid + 1] <= point) low = mid + 1;
			else high = mid;
		}
		return low;
	};
	const start = Math.max(0, index(top) - overscan);
	const end = Math.min(count, index(top + height) + 1 + overscan);
	return { start, end, before: offsets[start], after: offsets[count] - offsets[end] };
}

/** Window variable-height cards or whole cluster units. Selection and keyboard
 * navigation continue to operate on the complete, ordered page. */
export function virtualRows<T>(
	rows: () => T[],
	key: (row: T) => string,
	estimate: (row: T) => number,
	threshold = 30
) {
	let container: HTMLElement | undefined;
	let top = $state(0);
	let height = $state(0);
	let revision = $state(0);
	const measured = new Map<string, number>();
	const keys = $derived(rows().map(key));
	const offsets = $derived.by(() => {
		void revision;
		const result = [0];
		for (const [i, row] of rows().entries()) {
			result.push(result[i] + (measured.get(keys[i]) ?? estimate(row)));
		}
		return result;
	});
	const range = $derived(
		rows().length > threshold && typeof ResizeObserver !== 'undefined'
			? rowRange(offsets, top, height || 800)
			: { start: 0, end: rows().length, before: 0, after: 0 }
	);
	const items = $derived(rows().slice(range.start, range.end));

	$effect(() => {
		const current = new Set(keys);
		for (const id of measured.keys()) if (!current.has(id)) measured.delete(id);
	});

	function viewport(node: HTMLElement) {
		container = node;
		const sync = () => {
			top = node.scrollTop;
			height = node.clientHeight;
		};
		sync();
		const resize = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(sync) : null;
		resize?.observe(node);
		node.addEventListener('scroll', sync, { passive: true });
		return {
			destroy() {
				resize?.disconnect();
				node.removeEventListener('scroll', sync);
				container = undefined;
			}
		};
	}

	function measure(node: HTMLElement, id: string) {
		if (typeof ResizeObserver === 'undefined') return;
		const observer = new ResizeObserver(([entry]) => {
			const size = entry.borderBoxSize?.[0]?.blockSize ?? node.offsetHeight;
			if (!size || measured.get(id) === size) return;
			const index = keys.indexOf(id);
			if (index < 0) return;
			// A card which finishes expanding above the viewport must not
			// shift the row under the pointer. The scroller disables UA anchoring.
			if (container && offsets[index + 1] <= top) {
				container.scrollTop += size - (offsets[index + 1] - offsets[index]);
				top = container.scrollTop;
			}
			measured.set(id, size);
			revision++;
		});
		observer.observe(node);
		return { destroy: () => observer.disconnect() };
	}

	function show(index: number) {
		if (!container || index < 0 || index >= keys.length) return;
		container.scrollTop = offsets[index];
		top = container.scrollTop;
	}

	return {
		get items() {
			return items;
		},
		get before() {
			return range.before;
		},
		get after() {
			return range.after;
		},
		viewport,
		measure,
		show
	};
}
