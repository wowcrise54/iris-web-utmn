<!--
  Widget editor. Opens against a copy of the widget so cancel discards
  cleanly. Schema comes in as a prop (one fetch at the editor-page level).
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import {
		ArrowDownIcon,
		ArrowUpIcon,
		ChevronDownIcon,
		ChevronUpIcon,
		DatabaseIcon,
		FilterIcon,
		PaletteIcon,
		PlusIcon,
		SettingsIcon,
		XIcon
	} from 'lucide-svelte';
	import * as Dialog from '$lib/components/ui/dialog';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { Label } from '$lib/components/ui/label';
	import { Select, SelectContent, SelectItem, SelectTrigger } from '$lib/components/ui/select';
	import { Badge } from '$lib/components/ui/badge';
	import {
		parseWidgetRowLink,
		ROW_LINK_IDENTIFIER_COLUMNS,
		ROW_LINK_TARGETS
	} from '$lib/services/custom-dashboards.service';
	import type {
		DashboardSchema,
		DashboardWidget,
		DashboardWidgetField,
		DashboardFilter,
		WidgetRowLink,
		WidgetRowLinkTarget
	} from '$lib/services/custom-dashboards.service';
	import CompletionOwnerSelect from '../../CompletionOwnerSelect.svelte';
	import { RESPONSE_METRIC } from '$lib/services/custom-dashboards.service';
	import FieldRow from './FieldRow.svelte';
	import FilterRow from './FilterRow.svelte';
	import VisualizationOptions from './VisualizationOptions.svelte';

	type Props = {
		open: boolean;
		widget: DashboardWidget | null;
		schema: DashboardSchema | null;
		breadcrumbSection?: string;
		onSave: (widget: DashboardWidget) => void;
		onOpenChange: (open: boolean) => void;
	};

	let {
		open = $bindable(false),
		widget,
		schema,
		breadcrumbSection,
		onSave,
		onOpenChange
	}: Props = $props();

	type Tab = 'data' | 'filters' | 'visualization' | 'advanced';
	let activeTab: Tab = $state('data');

	// Working copy — only commits on Save.
	let draft: DashboardWidget = $state({
		name: '',
		chart_type: 'number',
		fields: [{ table: 'alerts', column: 'alert_id', aggregation: 'count', alias: 'total' }]
	});

	let groupByText = $state('');

	$effect(() => {
		if (widget) {
			draft = structuredClone($state.snapshot(widget)) as DashboardWidget;
			groupByText = (widget.group_by ?? []).join(', ');
			activeTab = 'data';
		}
	});

	const isResponse = $derived(draft.fields.some((f) => f.table === 'computed' && f.column === RESPONSE_METRIC));
	const ownerId = $derived(typeof draft.options?.completion_owner_id === 'number'
		? draft.options.completion_owner_id : undefined);

	function selectOwner(id: number | undefined) {
		const options = { ...draft.options };
		if (id === undefined) delete options.completion_owner_id;
		else options.completion_owner_id = id;
		draft.options = options;
	}

	function addField() {
		draft.fields = [...draft.fields, { table: '', column: '', aggregation: null, alias: null }];
	}

	function setField(idx: number, next: DashboardWidgetField) {
		draft.fields = draft.fields.map((f, i) => (i === idx ? next : f));
		if (next.table === 'computed' && next.column === RESPONSE_METRIC &&
			!['number', 'table', 'bar'].includes(draft.chart_type)) draft.chart_type = 'number';
	}

	function removeField(idx: number) {
		draft.fields = draft.fields.filter((_, i) => i !== idx);
	}

	function addFilter() {
		draft.filters = [
			...(draft.filters ?? []),
			{ table: '', column: '', operator: 'eq', value: '' }
		];
	}

	function setFilter(idx: number, next: DashboardFilter) {
		draft.filters = (draft.filters ?? []).map((f, i) => (i === idx ? next : f));
	}

	function removeFilter(idx: number) {
		draft.filters = (draft.filters ?? []).filter((_, i) => i !== idx);
	}

	type SortEntry = { key: string; dir: 'asc' | 'desc' };

	// Available sort keys = each field's alias (or table_column fallback).
	// Order matches the visible field order so the picker reflects what
	// the user actually built above.
	const sortableKeys = $derived.by(() => {
		if (isResponse) return [
			{ key: 'completion_owner_id', label: irisT("Owner at completion", $irisLocale) },
			{ key: 'count', label: irisT("Handled alerts", $irisLocale) },
			{ key: RESPONSE_METRIC, label: irisT("Average response time", $irisLocale) }
		];
		const seen = new Set<string>();
		const out: { key: string; label: string }[] = [];
		for (const f of draft.fields ?? []) {
			const key = f.alias || (f.table && f.column ? `${f.table}_${f.column}` : '');
			if (!key || seen.has(key)) continue;
			seen.add(key);
			const label = f.alias ? f.alias : f.table && f.column ? `${f.table}.${f.column}` : key;
			out.push({ key, label });
		}
		return out;
	});

	function getSortList(): SortEntry[] {
		const opts = (draft.options ?? {}) as Record<string, unknown>;
		const raw = opts.default_sort;
		if (!Array.isArray(raw)) return [];
		return (raw as unknown[]).flatMap((entry) => {
			if (typeof entry !== 'object' || entry === null) return [];
			const e = entry as Record<string, unknown>;
			const key = typeof e.key === 'string' ? e.key : '';
			if (!key) return [];
			const dir: 'asc' | 'desc' = e.dir === 'desc' ? 'desc' : 'asc';
			return [{ key, dir }];
		});
	}

	function setSortList(list: SortEntry[]) {
		const opts = { ...((draft.options ?? {}) as Record<string, unknown>) };
		if (list.length === 0) {
			delete opts.default_sort;
		} else {
			opts.default_sort = list;
		}
		draft.options = opts;
	}

	function addSortEntry() {
		const list = getSortList();
		const used = new Set(list.map((s) => s.key));
		const candidate = sortableKeys.find((k) => !used.has(k.key)) ?? sortableKeys[0];
		if (!candidate) return;
		setSortList([...list, { key: candidate.key, dir: 'asc' }]);
	}

	function updateSortEntry(idx: number, patch: Partial<SortEntry>) {
		const list = getSortList();
		list[idx] = { ...list[idx], ...patch };
		setSortList(list);
	}

	function removeSortEntry(idx: number) {
		setSortList(getSortList().filter((_, i) => i !== idx));
	}

	function moveSortEntry(idx: number, delta: number) {
		const list = getSortList();
		const next = idx + delta;
		if (next < 0 || next >= list.length) return;
		[list[idx], list[next]] = [list[next], list[idx]];
		setSortList(list);
	}

	// Columns a row link can read its identifier from: plain (non-aggregated)
	// fields and group-by columns, keyed the way the backend names them.
	const linkableKeys = $derived.by(() => {
		const seen = new Set<string>();
		const out: { key: string; label: string; source: string }[] = [];
		const add = (key: string, label: string, source: string) => {
			if (!key || seen.has(key)) return;
			seen.add(key);
			out.push({ key, label, source });
		};
		for (const f of draft.fields ?? []) {
			if (f.aggregation || !f.table || !f.column) continue;
			const source = `${f.table}.${f.column}`;
			add(f.alias || `${f.table}_${f.column}`, f.alias || source, source);
		}
		for (const entry of groupByText.split(',')) {
			const [table, column] = entry.trim().split('.', 2);
			if (!table || !column) continue;
			add(`${table}_${column}`, `${table}.${column}`, `${table}.${column}`);
		}
		return out;
	});

	function setRowLink(link: WidgetRowLink | null) {
		const opts = { ...((draft.options ?? {}) as Record<string, unknown>) };
		if (link) {
			opts.row_link = link;
		} else {
			delete opts.row_link;
		}
		draft.options = opts;
	}

	function setRowLinkTarget(target: string) {
		if (target !== 'case' && target !== 'alert') {
			setRowLink(null);
			return;
		}
		const current = parseWidgetRowLink(draft.options?.row_link);
		const keepKey = current && linkableKeys.some((k) => k.key === current.key);
		const preferred = linkableKeys.find((k) =>
			ROW_LINK_IDENTIFIER_COLUMNS[target as WidgetRowLinkTarget].includes(k.source)
		);
		const key = keepKey ? current.key : (preferred ?? linkableKeys[0])?.key;
		if (!key) return;
		setRowLink({ target, key });
	}

	function commit() {
		const parsedGroupBy = groupByText
			.split(',')
			.map((s) => s.trim())
			.filter((s) => s.length > 0);
		if (!isResponse && ownerId !== undefined) selectOwner(undefined);
		onSave({ ...draft, group_by: parsedGroupBy.length ? parsedGroupBy : undefined });
		onOpenChange(false);
	}
</script>

<Dialog.Root bind:open onOpenChange={(v) => onOpenChange(v)}>
	<Dialog.Content class="max-w-3xl">
		<Dialog.Header>
			<div class="flex flex-col gap-1">
				<Dialog.Title>{irisT("Edit widget", $irisLocale)}</Dialog.Title>
				{#if breadcrumbSection || draft.name}
					<div class="flex items-center gap-1 text-xs text-muted-foreground">
						{#if breadcrumbSection}
							<span>{irisT("In", $irisLocale)}</span>
							<span class="font-medium text-foreground">{breadcrumbSection}</span>
							<span>›</span>
						{/if}
						<Badge variant="secondary">{draft.chart_type}</Badge>
						<span class="font-medium text-foreground">{draft.name || irisT("Untitled", $irisLocale)}</span>
					</div>
				{/if}
			</div>
		</Dialog.Header>

		<div class="flex max-h-[60vh] min-h-0 flex-col gap-3 overflow-hidden">
			<div class="grid gap-2 sm:grid-cols-2">
				<div>
					<Label for="widget-name">{irisT("Name", $irisLocale)}</Label>
					<Input id="widget-name" bind:value={draft.name} placeholder={irisT("Widget name", $irisLocale)} />
				</div>
				<div>
					<Label for="widget-chart">{irisT("Chart type", $irisLocale)}</Label>
					<Select
						value={draft.chart_type}
						onValueChange={(v) => (draft.chart_type = v)}
						type="single"
					>
						<SelectTrigger>{draft.chart_type}</SelectTrigger>
						<SelectContent>
							{#each isResponse ? ['number', 'table', 'bar'] : schema?.chart_types ?? ['number', 'pie', 'bar', 'line', 'percentage', 'table', 'timechart'] as t (t)}
								<SelectItem value={t}>{t}</SelectItem>
							{/each}
						</SelectContent>
					</Select>
				</div>
			</div>

			<nav class="flex shrink-0 gap-0.5 border-b text-sm">
				{#each [{ id: 'data', label: 'Data', Icon: DatabaseIcon }, { id: 'filters', label: 'Filters', Icon: FilterIcon }, { id: 'visualization', label: 'Visualization', Icon: PaletteIcon }, { id: 'advanced', label: 'Advanced', Icon: SettingsIcon }] as tab (tab.id)}
					{@const isActive = activeTab === tab.id}
					<button
						type="button"
						class={`flex items-center gap-1 border-b-2 px-3 py-2 transition ${isActive ? 'border-primary text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
						onclick={() => (activeTab = tab.id as Tab)}
					>
						<tab.Icon class="size-4" />
						{tab.label}
					</button>
				{/each}
			</nav>

			<div class="flex grow flex-col gap-4 overflow-y-auto pr-1">
				{#if activeTab === 'data'}
					<section class="flex flex-col gap-2">
						<div class="flex items-center justify-between">
							<Label>{irisT("Fields", $irisLocale)}</Label>
							<Button variant="outline" size="sm" onclick={addField}>
								<PlusIcon class="size-3" /> {irisT("Field", $irisLocale)}
							</Button>
						</div>
						{#each draft.fields as field, idx (idx)}
							<FieldRow
								{field}
								{schema}
								removable={draft.fields.length > 1}
								onChange={(f) => setField(idx, f)}
								onRemove={() => removeField(idx)}
							/>
						{/each}
					</section>

					{#if isResponse}
						<p class="text-sm text-muted-foreground">
							{irisT("Choose table or bar to compare owners, or number for a single average. Select an employee under Filters.", $irisLocale)}
						</p>
					{:else}
					<section class="flex flex-col gap-2">
						<Label for="widget-group-by">{irisT("Group by (comma-separated table.column)", $irisLocale)}</Label>
						<Input
							id="widget-group-by"
							bind:value={groupByText}
							placeholder={irisT("severities.severity_name", $irisLocale)}
						/>
						{#if groupByText}
							<div class="flex flex-wrap gap-1">
								{#each groupByText
									.split(',')
									.map((s) => s.trim())
									.filter((s) => s) as g (g)}
									<Badge variant="secondary">{g}</Badge>
								{/each}
							</div>
						{/if}
					</section>
					{/if}
				{/if}

				{#if activeTab === 'filters'}
					{#if isResponse}
						<CompletionOwnerSelect owners={schema?.completion_owners ?? []} value={ownerId} onChange={selectOwner} />
						<p class="text-xs text-muted-foreground">
							{irisT("This selection is saved with the widget. A different dashboard owner filter will show no matching data.", $irisLocale)}
						</p>
					{:else}
					<section class="flex flex-col gap-2">
						<div class="flex items-center justify-between">
							<Label>{irisT("Filters", $irisLocale)}</Label>
							<Button variant="outline" size="sm" onclick={addFilter}>
								<PlusIcon class="size-3" /> {irisT("Filter", $irisLocale)}
							</Button>
						</div>
						{#if (draft.filters ?? []).length === 0}
							<p class="text-xs text-muted-foreground">
								{irisT("No widget-level filters. Dashboard-level filters still apply.", $irisLocale)}
							</p>
						{/if}
						{#each draft.filters ?? [] as filter, idx (idx)}
							<FilterRow
								{filter}
								{schema}
								onChange={(f) => setFilter(idx, f)}
								onRemove={() => removeFilter(idx)}
							/>
						{/each}
					</section>
					{/if}
				{/if}

				{#if activeTab === 'visualization'}
					{#if draft.chart_type === 'table'}
						{@const sortList = getSortList()}
						<section class="flex flex-col gap-2">
							<div class="flex items-center justify-between">
								<Label>{irisT("Default sort", $irisLocale)}</Label>
								<Button
									variant="outline"
									size="sm"
									disabled={sortableKeys.length === 0 || sortList.length >= sortableKeys.length}
									onclick={addSortEntry}
								>
									<PlusIcon class="size-3" /> {irisT("Sort key", $irisLocale)}
								</Button>
							</div>
							{#if sortableKeys.length === 0}
								<p class="text-xs text-muted-foreground">
									{irisT("Add fields above first — sort keys come from field aliases.", $irisLocale)}
								</p>
							{:else if sortList.length === 0}
								<p class="text-xs text-muted-foreground">
									{irisT("No default sort. Rows render in backend-returned order; users can click a header\n\t\t\t\t\t\t\t\t\tto sort interactively.", $irisLocale)}
								</p>
							{:else}
								<div class="flex flex-col gap-1">
									{#each sortList as entry, idx (`${idx}-${entry.key}`)}
										<div class="flex items-center gap-1">
											<span class="w-5 text-center text-xs text-muted-foreground">{idx + 1}</span>
											<Select
												value={entry.key}
												onValueChange={(v) => updateSortEntry(idx, { key: v })}
												type="single"
											>
												<SelectTrigger>{entry.key || irisT("Field", $irisLocale)}</SelectTrigger>
												<SelectContent>
													{#each sortableKeys as k (k.key)}
														<SelectItem value={k.key}>{k.label}</SelectItem>
													{/each}
												</SelectContent>
											</Select>
											<Button
												variant="outline"
												size="sm"
												onclick={() =>
													updateSortEntry(idx, { dir: entry.dir === 'asc' ? 'desc' : 'asc' })}
											>
												{#if entry.dir === 'asc'}
													<ArrowUpIcon class="size-3" /> {irisT("Asc", $irisLocale)}{:else}
													<ArrowDownIcon class="size-3" /> {irisT("Desc", $irisLocale)}{/if}
											</Button>
											<Button
												variant="ghost"
												size="icon"
												disabled={idx === 0}
												onclick={() => moveSortEntry(idx, -1)}
												title={irisT("Move up", $irisLocale)}
											>
												<ChevronUpIcon class="size-4" />
											</Button>
											<Button
												variant="ghost"
												size="icon"
												disabled={idx === sortList.length - 1}
												onclick={() => moveSortEntry(idx, 1)}
												title={irisT("Move down", $irisLocale)}
											>
												<ChevronDownIcon class="size-4" />
											</Button>
											<Button
												variant="ghost"
												size="icon"
												onclick={() => removeSortEntry(idx)}
												title={irisT("Remove", $irisLocale)}
											>
												<XIcon class="size-4" />
											</Button>
										</div>
									{/each}
								</div>
							{/if}
						</section>
						{@const rowLink = parseWidgetRowLink(draft.options?.row_link)}
						<section class="flex flex-col gap-2">
							<Label>{irisT("Row link", $irisLocale)}</Label>
							{#if linkableKeys.length === 0}
								<p class="text-xs text-muted-foreground">
									{irisT("Add a non-aggregated field holding a case or alert identifier (e.g.", $irisLocale)}
									<span class="font-mono">{irisT("cases.case_id", $irisLocale)}</span>{irisT(") to make rows clickable.", $irisLocale)}
								</p>
							{:else}
								<p class="text-xs text-muted-foreground">
									{irisT("Clicking a row opens the case or alert whose identifier is in the chosen column.\n\t\t\t\t\t\t\t\t\tCtrl/Cmd-click opens it in a new tab.", $irisLocale)}
								</p>
								<div class="grid gap-2 sm:grid-cols-2">
									<Select
										value={rowLink?.target ?? ''}
										onValueChange={setRowLinkTarget}
										type="single"
									>
										<SelectTrigger>
											{ROW_LINK_TARGETS.find((t) => t.value === rowLink?.target)?.label ?? irisT("(none)", $irisLocale)}
										</SelectTrigger>
										<SelectContent>
											<SelectItem value="">{irisT("(none)", $irisLocale)}</SelectItem>
											{#each ROW_LINK_TARGETS as t (t.value)}
												<SelectItem value={t.value}>{t.label}</SelectItem>
											{/each}
										</SelectContent>
									</Select>
									{#if rowLink}
										<Select
											value={rowLink.key}
											onValueChange={(v) => setRowLink({ target: rowLink.target, key: v })}
											type="single"
										>
											<SelectTrigger>
												{linkableKeys.find((k) => k.key === rowLink.key)?.label ?? rowLink.key}
											</SelectTrigger>
											<SelectContent>
												{#each linkableKeys as k (k.key)}
													<SelectItem value={k.key}>{k.label}</SelectItem>
												{/each}
											</SelectContent>
										</Select>
									{/if}
								</div>
							{/if}
						</section>
					{/if}

					<section class="flex flex-col gap-2">
						<Label for="widget-time-bucket">{irisT("Time bucket (optional, for line/timechart)", $irisLocale)}</Label>
						<Select
							value={draft.time_bucket ?? ''}
							onValueChange={(v) => (draft.time_bucket = v || null)}
							type="single"
						>
							<SelectTrigger>{draft.time_bucket || irisT("(none)", $irisLocale)}</SelectTrigger>
							<SelectContent>
								<SelectItem value="">{irisT("(none)", $irisLocale)}</SelectItem>
								{#each schema?.time_buckets ?? [] as b (b)}
									<SelectItem value={b}>{b}</SelectItem>
								{/each}
							</SelectContent>
						</Select>
					</section>

					<section class="flex flex-col gap-2">
						<div class="flex items-center justify-between">
							<Label>{irisT("Visualization", $irisLocale)}</Label>
						</div>
						<VisualizationOptions widget={draft} onChange={(w) => (draft = w)} />
					</section>
				{/if}

				{#if activeTab === 'advanced'}
					<section class="flex flex-col gap-3">
						<p class="text-xs text-muted-foreground">
							{irisT("Free-form options stored under", $irisLocale)} <span class="font-mono">{irisT("widget.options", $irisLocale)}</span>{irisT(". The raw\n\t\t\t\t\t\t\tobject below is what gets sent to the backend with this widget — useful for keys the\n\t\t\t\t\t\t\tUI doesn't surface (alternative time columns, ratio numerator/denominator keys,\n\t\t\t\t\t\t\tcapitalization overrides, etc).", $irisLocale)}
						</p>
						<textarea
							class="min-h-[200px] w-full rounded border bg-background p-2 font-mono text-xs"
							spellcheck="false"
							value={JSON.stringify(draft.options ?? {}, null, 2)}
							oninput={(e) => {
								const txt = (e.target as HTMLTextAreaElement).value;
								try {
									const parsed = JSON.parse(txt);
									if (typeof parsed === 'object' && parsed !== null) {
										draft = { ...draft, options: parsed };
									}
								} catch {
									/* ignore invalid keystrokes */
								}
							}}
						></textarea>
						<div>
							<Label class="text-xs">{irisT("Layout (read-only preview)", $irisLocale)}</Label>
							<pre class="overflow-auto rounded border bg-muted/40 p-2 text-2xs">{JSON.stringify(
									draft.layout ?? {},
									null,
									2
								)}</pre>
						</div>
					</section>
				{/if}
			</div>
		</div>

		<Dialog.Footer>
			<Button variant="outline" onclick={() => onOpenChange(false)}>{irisT("Cancel", $irisLocale)}</Button>
			<Button onclick={commit} disabled={!draft.name || draft.fields.length === 0}
				>{irisT("Save widget", $irisLocale)}</Button
			>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
