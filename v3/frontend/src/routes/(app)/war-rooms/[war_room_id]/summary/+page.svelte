<!--
  War room summary. Mirrors the case summary experience: a single
  collaborative markdown editor keyed by `war-room-summary:<id>` so
  everyone in the room sees the same living document. Backing store
  is `WarRoom.description` — the collab flush writes back to it on
  last-client-disconnect (see `iris_engine/collab/render.py` +
  `business/collab.flush_to_source`).
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { formatDate, formatTime } from '$lib/utils/time-formatter';
	import { getContext, onDestroy, onMount } from 'svelte';
	import {
		CheckCircle2Icon,
		CircleAlertIcon,
		CircleDotIcon,
		FileTextIcon,
		LoaderIcon,
		RefreshCwIcon,
		SaveIcon
	} from 'lucide-svelte';
	import { Button } from '$lib/components/ui/button';
	import { toast } from '$lib/components/ui/toast';
	import { MarkDownEditor } from '$lib/components/common/MarkDown';
	import { WAR_ROOM_CTX, type WarRoomContext } from '$lib/contexts/war-room.context.svelte';
	import { WarRoomsService } from '$lib/services/war-rooms.service';
	import { editorLeaveReason, guardLeave } from '$lib/hooks/leave-guard';

	const ctx = getContext<WarRoomContext>(WAR_ROOM_CTX);
	const warRoomId = $derived(ctx.idGetter());
	const room = $derived(ctx.room);

	// The saved summary, as the server has it
	let baseDescription = $state('');
	// The editor's content once it has reported any. Kept apart from the
	// baseline: the room is replaced on every room update (rename, state,
	// refresh...) and the collaborative editor ignores `value`, so
	// overwriting this would report unsaved edits as saved.
	let editorDescription = $state<string | null>(null);
	const description = $derived(editorDescription ?? baseDescription);

	let loading = $state(false);
	let saving = $state(false);
	let lastError = $state<string | null>(null);
	let savedAt = $state(0);

	let loadedTime = $state(new Date());
	let now = $state(new Date());

	const dirty = $derived(description !== baseDescription);
	// `dirty` also flips on a peer's edits: only ours warrant a prompt
	let editedHere = $state(false);
	let unsynced = $state(false);

	guardLeave(() => editorLeaveReason({ unsynced, unsaved: editedHere && dirty }));

	// Blank the editor state synchronously on room switch so the
	// {#key warRoomId} remount below doesn't briefly seed the new
	// editor with the previous room's description before the context
	// updates. Without this, `room` still points at the previous room
	// for the first tick after the URL changes, so the seed effect
	// below would flash the wrong content.
	let lastLoadedWarRoomId = -1;
	$effect(() => {
		const id = warRoomId;
		if (!Number.isFinite(id) || id === lastLoadedWarRoomId) return;
		lastLoadedWarRoomId = id;
		editorDescription = null;
		baseDescription = '';
		editedHere = false;
		unsynced = false;
		lastError = null;
	});

	// Seed the editor from the war room the layout already loaded.
	// The MarkDownEditor's collab layer will replace this with the
	// authoritative y_state as soon as it joins the doc; keeping a
	// local seed here means view-mode has something to render before
	// sync-init arrives.
	$effect(() => {
		baseDescription = room?.description ?? '';
	});

	const refresh = async () => {
		loading = true;
		lastError = null;
		const res = await WarRoomsService.get(warRoomId);
		if (res.ok && res.data && typeof res.data !== 'string') {
			ctx.setRoom(res.data);
			loadedTime = new Date();
		} else {
			lastError =
				typeof res.data === 'string' ? res.data : (res.error?.message ?? 'Failed to refresh');
		}
		loading = false;
	};

	// Explicit save button. The collab layer will also flush the
	// server-side snapshot on last-client-disconnect, but a manual
	// save via the REST patch keeps the muscle memory identical to
	// the case summary and gives the user a "known good" moment.
	const save = async () => {
		if (!room) return;
		const content = description;
		saving = true;
		lastError = null;
		const res = await WarRoomsService.update(warRoomId, { description: content });
		if (res.ok && res.data && typeof res.data !== 'string') {
			ctx.setRoom(res.data);
			// Edits made while saving are not part of this save
			if (editorDescription === content) {
				editorDescription = null;
				editedHere = false;
			}
			loadedTime = new Date();
			savedAt = Date.now();
		} else {
			lastError =
				typeof res.data === 'string' ? res.data : (res.error?.message ?? 'Failed to save');
			toast({
				title: irisT("Could not save summary", $irisLocale),
				description: lastError ?? undefined,
				variant: 'destructive'
			});
		}
		saving = false;
	};

	const relativeTime = (from: Date, to: Date): string => {
		const diff = Math.max(0, Math.round((to.getTime() - from.getTime()) / 1000));
		if (diff < 5) return 'just now';
		if (diff < 60) return `${diff}s ago`;
		if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
		if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
		return formatDate(from);
	};

	const lastSyncedRelative = $derived(relativeTime(loadedTime, now));
	const lastSyncedAbsolute = $derived(formatTime(loadedTime));

	let tickHandle: ReturnType<typeof setInterval> | null = null;
	onMount(() => {
		tickHandle = setInterval(() => (now = new Date()), 15_000);
	});
	onDestroy(() => {
		if (tickHandle) clearInterval(tickHandle);
	});
</script>

<!--
  VISUAL TEST (full-bleed): no wrapper padding and no card chrome — the
  summary is one continuous surface filling the workspace, matching the
  case summary page.
-->
<div class="flex h-full min-h-0 w-full flex-col">
	{#if room}
		<section class="flex min-h-0 grow flex-col bg-card text-card-foreground">
			<header
				class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-border/60 bg-muted/30 px-5 py-3"
			>
				<div class="flex min-w-0 items-center gap-2">
					<div
						class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
					>
						<FileTextIcon size={16} />
					</div>
					<div class="min-w-0">
						<h2 class="truncate text-sm font-semibold leading-tight">
							{room.name}
						</h2>
						<p class="truncate text-xs text-muted-foreground">{irisT("War room summary", $irisLocale)}</p>
					</div>
				</div>

				<div class="flex flex-wrap items-center gap-2">
					{#if lastError}
						<span
							class="inline-flex items-center gap-1 rounded-full bg-destructive/10 px-2 py-0.5 text-xs font-medium text-destructive"
						>
							<CircleAlertIcon size={12} />
							{irisT("Error", $irisLocale)}
						</span>
					{:else if saving}
						<span
							class="inline-flex items-center gap-1 rounded-full bg-blue-500/10 px-2 py-0.5 text-xs font-medium text-blue-600 dark:text-blue-400"
						>
							<LoaderIcon size={12} class="animate-spin" />
							{irisT("Saving…", $irisLocale)}
						</span>
					{:else if dirty}
						<span
							class="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-400"
						>
							<CircleDotIcon size={12} />
							{irisT("Unsaved changes", $irisLocale)}
						</span>
					{:else}
						<span
							class="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-400"
						>
							<CheckCircle2Icon size={12} />
							{irisT("All changes saved", $irisLocale)}
						</span>
					{/if}

					<span
						class="hidden text-xs text-muted-foreground sm:inline"
						title={`Last synced at ${lastSyncedAbsolute}`}
					>
						{irisT("Synced", $irisLocale)} {lastSyncedRelative}
					</span>

					<div class="flex items-center gap-1">
						<Button variant="ghost" size="xs" disabled={loading} onclick={refresh} title={irisT("Refresh", $irisLocale)}>
							<RefreshCwIcon size={12} class={loading ? 'animate-spin' : ''} />
							<span class="ml-1 hidden sm:inline">{irisT("Refresh", $irisLocale)}</span>
						</Button>

						<Button
							variant="default"
							size="xs"
							disabled={saving || !dirty}
							onclick={save}
							title={irisT("Save", $irisLocale)}
						>
							<SaveIcon size={12} />
							<span class="ml-1 hidden sm:inline">{irisT("Save", $irisLocale)}</span>
						</Button>
					</div>
				</div>
			</header>

			{#if lastError}
				<div
					class="border-b border-destructive/30 bg-destructive/5 px-5 py-2 text-xs text-destructive"
				>
					{lastError}
				</div>
			{/if}

			<!--
			  VISUAL TEST (full-bleed): the editor body takes the remaining
			  workspace height (`grow` + `min-h-0`) instead of the
			  `max-h-[calc(100vh-14rem)]` guess, so the surface reaches the
			  bottom of the viewport. Long summaries still scroll here.
			-->
			<div class="min-h-0 grow overflow-y-auto p-5">
				<!--
				  Keyed on `warRoomId` for the same reason as the case-summary
				  editor: SvelteKit reuses this page component across a room
				  switch (topbar picker jumps between rooms) and the editor's
				  Yjs binding is captured at construction, so a bare mount
				  would keep showing the previous room's document.
				-->
				{#key warRoomId}
					<MarkDownEditor
						value={description}
						onChange={(v) => (editorDescription = v)}
						onSave={() => save()}
						collabMode="war-room-summary"
						{warRoomId}
						{savedAt}
						onLocalEdit={() => (editedHere = true)}
						onSyncStateChange={(v) => (unsynced = v)}
					/>
				{/key}
			</div>
		</section>
	{:else}
		<div class="flex h-32 w-full items-center justify-center text-sm text-muted-foreground">
			{irisT("Loading…", $irisLocale)}
		</div>
	{/if}
</div>
