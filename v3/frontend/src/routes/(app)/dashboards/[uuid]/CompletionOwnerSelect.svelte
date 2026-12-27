<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	import type { CompletionOwner } from '$lib/services/custom-dashboards.service';

	const locale = useLocale();
	let { owners, value, onChange }: {
		owners: CompletionOwner[];
		value?: number;
		onChange: (id: number | undefined) => void;
	} = $props();
</script>

<label class="flex min-w-48 flex-col gap-1 text-sm font-medium">
	{irisT("Response time · Owner at completion", $locale)}
	<select
		class="h-9 max-w-80 rounded-md border border-input bg-background px-2 text-sm font-normal"
		value={value ?? ''}
		onchange={(e) => onChange(Number(e.currentTarget.value) || undefined)}
	>
		<option value="">{irisT("All employees", $locale)}</option>
		{#if value && !owners.some((owner) => owner.id === value)}
			<option value={value}>#{value}</option>
		{/if}
		{#each owners as owner (owner.id)}
			<option value={owner.id}>{owner.label}</option>
		{/each}
	</select>
</label>
