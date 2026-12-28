<!--
  History dialog of a tracker: the log of one row, or (row = null)
  the last events of the whole tracker ("Activity").
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { untrack } from 'svelte';
	import { History, Loader2 } from 'lucide-svelte';
	import {
		Dialog,
		DialogContent,
		DialogDescription,
		DialogHeader,
		DialogTitle
	} from '$lib/components/ui/dialog';
	import {
		CaseTrackersService,
		caseTrackerRowLabel,
		type CaseTracker,
		type CaseTrackerHistoryQuery,
		type CaseTrackerRow
	} from '$lib/services/case-trackers.service';
	import type { TrackerEvent, TrackerStep } from '$lib/services/war-room-trackers.service';
	import { mediumDateTimeFormatter } from '$lib/utils/time-formatter';
	import { describeTrackerEvent } from '$lib/components/common/trackers/tracker-helpers';

	type Props = {
		open: boolean;
		caseId: number;
		tracker: CaseTracker;
		steps: TrackerStep[];
		/** null = the whole tracker. */
		row: CaseTrackerRow | null;
		/** Rows of the tracker, to name the rows of tracker-wide events. */
		rows?: CaseTrackerRow[];
		/** Bumped by the parent when the rows changed. */
		version?: number;
	};

	let { open = $bindable(), caseId, tracker, steps, row, rows = [], version = 0 }: Props = $props();

	let events = $state<TrackerEvent[]>([]);
	let loading = $state(false);
	let failed = $state(false);
	let seq = 0;

	const query = (r: CaseTrackerRow | null): CaseTrackerHistoryQuery | null => {
		if (!r) return {};
		if (r.row_id != null) return { row_id: r.row_id };
		if (r.item_type && r.item_id != null) return { item_type: r.item_type, item_id: r.item_id };
		return null;
	};

	const load = async () => {
		const q = query(row);
		const mine = ++seq;
		if (q === null) {
			events = [];
			return;
		}
		loading = true;
		failed = false;
		const res = await CaseTrackersService.history(caseId, tracker.id, q);
		if (mine !== seq) return;
		loading = false;
		if (res.ok && Array.isArray(res.data)) events = res.data;
		else {
			events = [];
			failed = true;
		}
	};

	$effect(() => {
		void version;
		void row;
		if (open) untrack(() => void load());
	});

	const rowName = (e: TrackerEvent): string | null => {
		if (row || !e.row_key) return null;
		const r = rows.find((x) => x.key === e.row_key);
		if (r) return caseTrackerRowLabel(r);
		const d = (e.details ?? {}) as Record<string, unknown>;
		return typeof d.label === 'string' ? d.label : e.row_key;
	};
</script>

<Dialog bind:open>
	<DialogContent class="flex max-h-[85vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-xl">
		<DialogHeader class="border-b px-6 py-4">
			<DialogTitle class="flex items-center gap-2">
				<History class="h-4 w-4 text-primary" aria-hidden="true" />
				{row ? caseTrackerRowLabel(row) || irisT("Row", $irisLocale) : `${tracker.name} — activity`}
			</DialogTitle>
			<DialogDescription>
				{row ? irisT("Every change made to this row.", $irisLocale) : irisT("The last changes made in this tracker.", $irisLocale)}
			</DialogDescription>
		</DialogHeader>

		<div class="flex-1 overflow-y-auto px-6 py-4" data-testid="tracker-history">
			{#if loading && events.length === 0}
				<div class="flex justify-center py-8">
					<Loader2 class="h-4 w-4 animate-spin text-muted-foreground" />
				</div>
			{:else if failed}
				<p class="py-6 text-center text-xs text-destructive">{irisT("Unable to load the history.", $irisLocale)}</p>
			{:else if events.length === 0}
				<p class="py-6 text-center text-xs text-muted-foreground">{irisT("No change recorded yet.", $irisLocale)}</p>
			{:else}
				<ol class="relative ml-1.5 border-l pl-4">
					{#each events as e (e.id)}
						{@const name = rowName(e)}
						<li class="mb-3 last:mb-0" data-testid="tracker-history-event">
							<span
								class="absolute -left-[0.3rem] mt-1.5 h-2 w-2 rounded-full bg-muted-foreground/60"
								aria-hidden="true"
							></span>
							<p class="text-xs">
								<span class="font-medium">{e.user?.name ?? irisT("Someone", $irisLocale)}</span>
								{describeTrackerEvent(e, { steps, columns: tracker.columns })}
								{#if name}
									<span class="text-muted-foreground">{irisT("on", $irisLocale)}</span>
									<span class="font-medium">{name}</span>
								{/if}
							</p>
							<p class="text-2xs text-muted-foreground">
								{mediumDateTimeFormatter(e.created_at)}
							</p>
						</li>
					{/each}
				</ol>
			{/if}
		</div>
	</DialogContent>
</Dialog>
