<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { onMount } from 'svelte';
	import {
		CaseService,
		type CaseAccessGroupRow,
		type CaseIdentifier
	} from '$lib/services/case.service';
	import SearchSelect from '$lib/components/common/selects/SearchSelect.svelte';
	import { ACCESS_OPTIONS } from './consts';

	type Props = {
		caseId: CaseIdentifier;
		groupIds?: string[];
		access?: string;
		/** The groups offered, bound out so the caller can name them. */
		groups?: CaseAccessGroupRow[];
	};

	let {
		caseId,
		groupIds = $bindable<string[]>([]),
		access = $bindable<string>(''),
		groups = $bindable<CaseAccessGroupRow[]>([])
	}: Props = $props();

	let loading = $state(false);

	const opts = $derived.by(() =>
		groups.map((g) => ({ value: String(g.group_id), label: g.group_name }))
	);

	onMount(async () => {
		loading = true;
		try {
			// Case-scoped list: `/manage/groups` is administrators only.
			const res = await CaseService.listAccessGroups(caseId);
			groups = Array.isArray(res?.data) ? res.data : [];
		} finally {
			loading = false;
		}
	});
</script>

<div class="rounded-md border border-border bg-muted/30 p-3">
	<p class="mb-3 text-xs text-muted-foreground">
		{irisT("Pick one or more groups and an access level. Every member of the selected groups will receive\n\t\tthat access on this case.", $irisLocale)}
	</p>

	{#if loading}
		<div class="py-4 text-center text-xs text-muted-foreground">{irisT("Loading groups…", $irisLocale)}</div>
	{:else if groups.length === 0}
		<div class="py-4 text-center text-xs text-muted-foreground">{irisT("No groups available.", $irisLocale)}</div>
	{:else}
		<div class="grid grid-cols-1 gap-3 sm:grid-cols-[2fr_1fr]">
			<label class="flex flex-col gap-1">
				<span class="text-2xs font-medium uppercase tracking-wide text-muted-foreground">
					{irisT("Groups", $irisLocale)}
				</span>
				<SearchSelect
					size="sm"
					multiple
					value={groupIds}
					options={opts}
					placeholder={irisT("Select group(s)", $irisLocale)}
					searchPlaceholder={irisT("Search groups…", $irisLocale)}
					onChange={(v) => (groupIds = v as string[])}
				/>
			</label>

			<label class="flex flex-col gap-1">
				<span class="text-2xs font-medium uppercase tracking-wide text-muted-foreground">
					{irisT("Access level", $irisLocale)}
				</span>
				<SearchSelect
					size="sm"
					value={access}
					options={ACCESS_OPTIONS}
					placeholder={irisT("Select access", $irisLocale)}
					searchPlaceholder={irisT("Search", $irisLocale)}
					onChange={(value) => (access = value as string)}
				/>
			</label>
		</div>
	{/if}
</div>
