<!--
  One filter rule (table.column operator value). Value input swaps shape
  by operator: comma-list for in/nin, two inputs for between, none for
  is_null/is_not_null, single for the rest. Backend validates types per
  column.
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { XIcon } from 'lucide-svelte';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { Select, SelectContent, SelectItem, SelectTrigger } from '$lib/components/ui/select';
	import { isNullFilterOperator } from '$lib/services/custom-dashboards.service';
	import type { DashboardFilter, DashboardSchema } from '$lib/services/custom-dashboards.service';

	type Props = {
		filter: DashboardFilter;
		schema: DashboardSchema | null;
		onChange: (next: DashboardFilter) => void;
		onRemove: () => void;
	};

	let { filter, schema, onChange, onRemove }: Props = $props();

	const tableOptions = $derived(schema?.tables ?? []);
	const columnOptions = $derived(schema?.columns?.[filter.table] ?? []);
	const operatorOptions = $derived(schema?.operators ?? []);

	function patch(updates: Partial<DashboardFilter>) {
		onChange({ ...filter, ...updates });
	}

	function valueAsArray(): [string, string] {
		if (Array.isArray(filter.value) && filter.value.length === 2) {
			return [String(filter.value[0] ?? ''), String(filter.value[1] ?? '')];
		}
		return ['', ''];
	}
</script>

<div class="flex items-start gap-2">
	<div class="grid grow grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_1fr_1.5fr]">
		<Select
			value={filter.table ?? ''}
			onValueChange={(v) => patch({ table: v, column: '' })}
			type="single"
		>
			<SelectTrigger>{filter.table || irisT("Table", $irisLocale)}</SelectTrigger>
			<SelectContent>
				{#each tableOptions as t (t)}
					<SelectItem value={t}>{t}</SelectItem>
				{/each}
			</SelectContent>
		</Select>

		<Select value={filter.column ?? ''} onValueChange={(v) => patch({ column: v })} type="single">
			<SelectTrigger>{filter.column || irisT("Column", $irisLocale)}</SelectTrigger>
			<SelectContent>
				{#each columnOptions as c (c)}
					<SelectItem value={c}>{c}</SelectItem>
				{/each}
			</SelectContent>
		</Select>

		<Select
			value={filter.operator ?? ''}
			onValueChange={(v) =>
				patch(isNullFilterOperator(v) ? { operator: v, value: null } : { operator: v })}
			type="single"
		>
			<SelectTrigger>{filter.operator || irisT("Operator", $irisLocale)}</SelectTrigger>
			<SelectContent>
				{#each operatorOptions as o (o)}
					<SelectItem value={o}>{o}</SelectItem>
				{/each}
			</SelectContent>
		</Select>

		{#if isNullFilterOperator(filter.operator)}
			<div class="flex h-9 items-center px-2 text-xs text-muted-foreground">{irisT("No value needed", $irisLocale)}</div>
		{:else if filter.operator === 'between'}
			{@const [lo, hi] = valueAsArray()}
			<div class="flex gap-1">
				<Input
					placeholder={irisT("from", $irisLocale)}
					value={lo}
					oninput={(e) => patch({ value: [(e.target as HTMLInputElement).value, hi] })}
				/>
				<Input
					placeholder={irisT("to", $irisLocale)}
					value={hi}
					oninput={(e) => patch({ value: [lo, (e.target as HTMLInputElement).value] })}
				/>
			</div>
		{:else if filter.operator === 'in' || filter.operator === 'nin'}
			<Input
				placeholder={irisT("comma-separated values", $irisLocale)}
				value={Array.isArray(filter.value) ? filter.value.join(',') : String(filter.value ?? '')}
				oninput={(e) =>
					patch({
						value: (e.target as HTMLInputElement).value
							.split(',')
							.map((v) => v.trim())
							.filter((v) => v.length > 0)
					})}
			/>
		{:else}
			<Input
				placeholder={irisT("value", $irisLocale)}
				value={Array.isArray(filter.value) ? '' : String(filter.value ?? '')}
				oninput={(e) => patch({ value: (e.target as HTMLInputElement).value })}
			/>
		{/if}
	</div>
	<Button variant="ghost" size="icon" onclick={onRemove} title={irisT("Remove filter", $irisLocale)}>
		<XIcon class="size-4" />
	</Button>
</div>
