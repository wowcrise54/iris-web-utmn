<!--
  Asset payload fields, shared by "Add asset" and the staging editor.
  Without `withStatuses` (an Assets Manager asset, which has none) the
  compromise and analysis statuses are not offered.
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { Input } from '$lib/components/ui/input';
	import { Textarea } from '$lib/components/ui/textarea';
	import SearchSelect, {
		type SelectOption
	} from '$lib/components/common/selects/SearchSelect.svelte';
	import { COMPROMISE_STATUS } from '$lib/constants/compromise_status';
	import type { AssetType } from '$lib/services/asset-types.service';
	import type { AnalysisStatusItem } from '$lib/services/analysis-status.service';
	import type { AssetForm } from './helpers';

	type Props = {
		form: AssetForm;
		assetTypes: AssetType[];
		analysisStatuses: AnalysisStatusItem[];
		idPrefix?: string;
		withStatuses?: boolean;
	};

	let {
		form = $bindable(),
		assetTypes,
		analysisStatuses,
		idPrefix = 'scope-asset',
		withStatuses = true
	}: Props = $props();

	const typeOptions = $derived<SelectOption[]>(
		assetTypes.map((t) => ({ value: String(t.asset_id), label: t.asset_name }))
	);

	const compromiseOptions = Object.entries(COMPROMISE_STATUS).map(([id, name]) => ({
		id,
		name
	}));

	const selectClass = 'mt-1 h-9 w-full rounded-md border bg-background px-2 text-sm';
	const labelClass = 'text-xs font-medium text-muted-foreground';
</script>

<div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
	<div>
		<label class={labelClass} for={`${idPrefix}-name`}>{irisT("Name (required)", $irisLocale)}</label>
		<Input
			id={`${idPrefix}-name`}
			value={form.asset_name}
			oninput={(e) => (form.asset_name = (e.target as HTMLInputElement).value)}
			maxlength={155}
			placeholder={irisT("DC01", $irisLocale)}
			class="mt-1"
			aria-required="true"
		/>
	</div>
	<div>
		<span class={labelClass} id={`${idPrefix}-type-label`}>{irisT("Type (required)", $irisLocale)}</span>
		<div class="mt-1" aria-labelledby={`${idPrefix}-type-label`}>
			<SearchSelect
				value={form.asset_type_id}
				options={typeOptions}
				placeholder={irisT("Select asset type", $irisLocale)}
				searchPlaceholder={irisT("Search asset type...", $irisLocale)}
				onChange={(v) => (form.asset_type_id = Array.isArray(v) ? (v[0] ?? '') : v)}
			/>
		</div>
	</div>
	<div>
		<label class={labelClass} for={`${idPrefix}-ip`}>{irisT("IP", $irisLocale)}</label>
		<Input
			id={`${idPrefix}-ip`}
			value={form.asset_ip}
			oninput={(e) => (form.asset_ip = (e.target as HTMLInputElement).value)}
			maxlength={255}
			placeholder="10.0.0.5"
			class="mt-1 font-mono"
		/>
	</div>
	<div>
		<label class={labelClass} for={`${idPrefix}-domain`}>{irisT("Domain", $irisLocale)}</label>
		<Input
			id={`${idPrefix}-domain`}
			value={form.asset_domain}
			oninput={(e) => (form.asset_domain = (e.target as HTMLInputElement).value)}
			maxlength={255}
			placeholder="corp.example"
			class="mt-1"
		/>
	</div>
	{#if withStatuses}
		<div>
			<label class={labelClass} for={`${idPrefix}-compromise`}>{irisT("Compromise", $irisLocale)}</label>
			<select
				id={`${idPrefix}-compromise`}
				class={selectClass}
				value={form.asset_compromise_status_id}
				onchange={(e) => (form.asset_compromise_status_id = (e.target as HTMLSelectElement).value)}
			>
				<option value="">{irisT("Not set", $irisLocale)}</option>
				{#each compromiseOptions as o (o.id)}
					<option value={o.id}>{o.name}</option>
				{/each}
			</select>
		</div>
		<div>
			<label class={labelClass} for={`${idPrefix}-analysis`}>{irisT("Analysis status", $irisLocale)}</label>
			<select
				id={`${idPrefix}-analysis`}
				class={selectClass}
				value={form.analysis_status_id}
				onchange={(e) => (form.analysis_status_id = (e.target as HTMLSelectElement).value)}
			>
				<option value="">{irisT("Default", $irisLocale)}</option>
				{#each analysisStatuses as s (s.id)}
					<option value={String(s.id)}>{s.name}</option>
				{/each}
			</select>
		</div>
	{/if}
	<div class="sm:col-span-2">
		<label class={labelClass} for={`${idPrefix}-tags`}>{irisT("Tags (comma separated)", $irisLocale)}</label>
		<Input
			id={`${idPrefix}-tags`}
			value={form.asset_tags}
			oninput={(e) => (form.asset_tags = (e.target as HTMLInputElement).value)}
			placeholder={irisT("domain-controller, tier0", $irisLocale)}
			class="mt-1"
		/>
	</div>
	<div class="sm:col-span-2">
		<label class={labelClass} for={`${idPrefix}-description`}>{irisT("Description", $irisLocale)}</label>
		<Textarea
			id={`${idPrefix}-description`}
			value={form.asset_description}
			oninput={(e) => (form.asset_description = (e.target as HTMLTextAreaElement).value)}
			rows={3}
			class="mt-1"
		/>
	</div>
</div>
