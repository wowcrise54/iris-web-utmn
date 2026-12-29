<!--
  Top-of-app banner strip. Fetches the currently-active banners from
  `/manage/banners/active` on mount and every 60s afterwards, filters
  out any banners the current user has dismissed locally, and renders
  the survivors as a stack of <TopBanner> rows.

  Polling is best-effort — a request failure keeps the previous list so
  a transient blip doesn't blank out an in-flight maintenance notice.
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import { pollWhileVisible } from '$lib/utils/visibility';
	import { onApiEvent } from '$lib/services/api-events';
	import { BannersService, type Banner } from '$lib/services/banners.service';
	import { dismissedBanners } from '$lib/stores/dismissed-banners.store.svelte';
	import TopBanner from './TopBanner.svelte';

	const POLL_INTERVAL_MS = 60_000;

	let banners = $state<Banner[]>([]);
	let etag: string | undefined;
	let active: AbortController | undefined;

	async function refresh() {
		active?.abort();
		active = new AbortController();
		const { signal } = active;
		const res = await BannersService.listActive({
			skipAuthRedirect: true, signal, headers: etag ? { 'If-None-Match': etag } : undefined
		});
		if (signal.aborted || res.status === 304) return;
		if (res.ok && Array.isArray(res.data)) {
			etag = res.headers?.get('etag') ?? undefined;
			banners = res.data;
		} else if (res.status === 401 || res.status === 403) {
			etag = undefined;
			banners = [];
		}
	}

	onMount(() => {
		const stop = pollWhileVisible(refresh, POLL_INTERVAL_MS, true);
		const off = onApiEvent(({ method, path, ok }) => {
			if (ok && method !== 'GET' && path.startsWith('/manage/banners') && !document.hidden)
				void refresh();
		});
		return () => { stop(); off(); active?.abort(); };
	});

	const visible = $derived(
		banners.filter((b) => !(b.dismissable && dismissedBanners.isDismissed(b)))
	);
</script>

{#if visible.length > 0}
	<div class="shrink-0" data-testid="top-banners">
		{#each visible as banner (banner.id)}
			<TopBanner {banner} />
		{/each}
	</div>
{/if}
