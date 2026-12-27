<!--
  Dashboard view. Loads the dashboard definition, posts /render with the
  filter bar values, and lays the returned widgets out into ECharts /
  KPI tiles. System dashboards hide the Edit button.
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import {
		fromDateTimeInputValue,
		toDateTimeInputValue,
		toNaiveUtc
	} from '$lib/utils/time-formatter';
	import CompletionOwnerSelect from './CompletionOwnerSelect.svelte';
	import type { CompletionOwner } from '$lib/services/custom-dashboards.service';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { Edit2Icon, ArrowLeftIcon } from 'lucide-svelte';
	import { Button } from '$lib/components/ui/button';
	import { Card, CardContent, CardHeader, CardTitle } from '$lib/components/ui/card';
	import { Input } from '$lib/components/ui/input';
	import { Label } from '$lib/components/ui/label';
	import { RESPONSE_METRIC } from '$lib/services/custom-dashboards.service';
	import { Chart, WidgetTable } from '$lib/components/ui/chart';
	import {
		Tooltip,
		TooltipContent,
		TooltipProvider,
		TooltipTrigger
	} from '$lib/components/ui/tooltip';
	import { HelpCircleIcon } from 'lucide-svelte';
	import {
		CustomDashboardsService,
		parseWidgetRowLink,
		safeCssColor,
		safeCssPalette,
		type CustomDashboard,
		type RenderedSection,
		type RenderedWidget
	} from '$lib/services/custom-dashboards.service';

	const dashboardText = (text: string = "") => dashboard?.is_system ? irisT(text, $irisLocale) : text;

	let dashboard: CustomDashboard | null = $state(null);
	let widgets: RenderedWidget[] = $state([]);
	let renderedSections: RenderedSection[] = $state([]);
	let loading = $state(true);
	let error: string | null = $state(null);

	// Default to a 30-day rolling window on first paint. Without a
	// default, aggregates like MTTD/MTTR span all history — a small tail
	// of very-old resolved alerts drags the mean into "23 days" territory
	// and the KPI is meaningless on first glance. 30 days is the SOC-
	// standard "recent" window and matches how analysts read these tiles.
	// The analyst can widen with the preset chips or clear via Reset.
	function _initialWindow(): { start: string; end: string } {
		const now = Date.now();
		const thirtyDaysAgo = now - 30 * 24 * 60 * 60 * 1000;
		return { start: toDateTimeInputValue(thirtyDaysAgo), end: toDateTimeInputValue(now) };
	}
	const _defaultWindow = _initialWindow();
	let owners = $state<CompletionOwner[] | undefined>();
	let ownerId = $state<number | undefined>();
	let pendingRender: AbortController | undefined;
	let filterStart = $state(_defaultWindow.start);
	let filterEnd = $state(_defaultWindow.end);

	const uuid = $derived(page.params.uuid);

	// Preset time ranges mirror the old jQuery UI's quick-pick chips.
	// Each preset writes both start and end as ISO datetime-local strings
	// (YYYY-MM-DDTHH:mm, in the user's display timezone) so the existing
	// Input bindings pick them up; `render` converts them to UTC.
	const TIME_PRESETS = $derived([
		{ label: irisT("Last 15 minutes", $irisLocale), minutes: 15 },
		{ label: irisT("Last hour", $irisLocale), minutes: 60 },
		{ label: irisT("Last 12 hours", $irisLocale), minutes: 60 * 12 },
		{ label: irisT("Last 7 days", $irisLocale), minutes: 60 * 24 * 7 },
		{ label: irisT("Last 30 days", $irisLocale), minutes: 60 * 24 * 30 },
		{ label: irisT("Last 90 days", $irisLocale), minutes: 60 * 24 * 90 },
		{ label: irisT("Last 6 months", $irisLocale), minutes: 60 * 24 * 182 },
		{ label: irisT("Last 1 year", $irisLocale), minutes: 60 * 24 * 365 },
		{ label: irisT("Last 2 years", $irisLocale), minutes: 60 * 24 * 365 * 2 },
		{ label: irisT("Last 5 years", $irisLocale), minutes: 60 * 24 * 365 * 5 }
	] as const);

	function applyPreset(minutes: number) {
		const end = Date.now();
		const start = end - minutes * 60 * 1000;
		filterStart = toDateTimeInputValue(start);
		filterEnd = toDateTimeInputValue(end);
		render();
	}

	function resetFilters() {
		ownerId = undefined;
		filterStart = '';
		filterEnd = '';
		render();
	}

	async function load(id: string, signal: AbortSignal) {
		loading = true;
		error = null;
		dashboard = null;
		owners = undefined;
		ownerId = undefined;
		widgets = [];
		renderedSections = [];
		const detail = await CustomDashboardsService.get(id, { signal });
		if (signal.aborted || id !== uuid) return;
		if (!detail.ok || !detail.data || typeof detail.data === 'string') {
			error = detail.error?.message ?? irisT('Failed to load dashboard.', $irisLocale);
			loading = false;
			return;
		}
		dashboard = detail.data;
		await render();
	}

	async function render() {
		if (!dashboard || !uuid || dashboard.dashboard_uuid !== uuid) return;
		pendingRender?.abort();
		pendingRender = new AbortController();
		const { signal } = pendingRender;
		const id = uuid;
		const body = {
			definition: dashboard.definition,
			filters: { completion_owner_id: ownerId },
			timeframe: {
				start: toNaiveUtc(fromDateTimeInputValue(filterStart)),
				end: toNaiveUtc(fromDateTimeInputValue(filterEnd))
			}
		};
		const response = await CustomDashboardsService.render(id, body, { signal });
		if (signal.aborted || id !== uuid) return;
		loading = false;
		error = null;
		if (response.ok && response.data && typeof response.data !== 'string') {
			owners = response.data.completion_owners;
			widgets = response.data.widgets;
			renderedSections = response.data.sections ?? [];
		} else {
			error = response.error?.message ?? irisT('Failed to render dashboard.', $irisLocale);
		}
	}

	// Map the widget's persisted size hint to a Tailwind col-span class. The
	// view-page grid is 12 columns at lg and 6 at md so the same size hints
	// degrade reasonably on smaller screens.
	function sizeClass(widget: RenderedWidget): string {
		const layout = (widget.layout ?? {}) as Record<string, unknown>;
		const size = String(layout.widget_size ?? '').toLowerCase();
		if (size === 'full') return 'md:col-span-6 lg:col-span-12';
		if (size === 'half') return 'md:col-span-3 lg:col-span-6';
		if (size === 'third') return 'md:col-span-2 lg:col-span-4';
		if (size === 'kpi' || size === 'quarter') return 'md:col-span-2 lg:col-span-3';
		if (widget.chart_type === 'number' || widget.chart_type === 'percentage')
			return 'md:col-span-2 lg:col-span-3';
		return 'md:col-span-3 lg:col-span-6';
	}

	function widgetColor(widget: RenderedWidget): string | undefined {
		return safeCssColor((widget.options as Record<string, unknown> | undefined)?.color);
	}

	function widgetPalette(widget: RenderedWidget): string[] | undefined {
		return safeCssPalette((widget.options as Record<string, unknown> | undefined)?.palette);
	}

	function resolveKpiColor(widget: RenderedWidget): string | undefined {
		const base = widgetColor(widget);
		const numeric = typeof widget.value === 'number' ? widget.value : null;
		const thresholds = (widget.options as Record<string, unknown> | undefined)?.thresholds;
		if (numeric === null || !Array.isArray(thresholds)) return base;
		for (const raw of thresholds) {
			if (typeof raw !== 'object' || raw === null) continue;
			const t = raw as { op?: string; value?: number | string; color?: unknown };
			const cmpValue = typeof t.value === 'number' ? t.value : Number(t.value);
			const validatedColor = safeCssColor(t.color);
			if (!Number.isFinite(cmpValue) || !validatedColor) continue;
			const hit =
				(t.op === 'gte' && numeric >= cmpValue) ||
				(t.op === 'gt' && numeric > cmpValue) ||
				(t.op === 'lte' && numeric <= cmpValue) ||
				(t.op === 'lt' && numeric < cmpValue) ||
				(t.op === 'eq' && numeric === cmpValue);
			if (hit) return validatedColor;
		}
		return base;
	}

	// Widget-authored help text surfaces as a ? tooltip next to the KPI
	// title. Keeps definitions colocated with the widget definition itself
	// (in options.help) rather than baked into the frontend, so a cloned
	// dashboard carries its own explanations.
	function widgetHelp(widget: RenderedWidget): string | null {
		const h = (widget.options as Record<string, unknown> | undefined)?.help;
		return typeof h === 'string' && h.trim() ? dashboardText(h) : null;
	}

	function formatValue(widget: RenderedWidget): string {
		if (widget.formatted_value) {
            if ($irisLocale === 'ru' && widget.options?.value_format === 'duration') {
                return widget.formatted_value.replace(/(\d+)d\b/g, '$1 д').replace(/(\d+)h\b/g, '$1 ч').replace(/(\d+)m\b/g, '$1 мин').replace(/(\d+)s\b/g, '$1 с');
            }
            return widget.formatted_value;
        }
		const v = widget.value;
		if (v === null || v === undefined) return '—';
		return typeof v === 'number' ? v.toLocaleString() : String(v);
	}

	$effect(() => {
		if (!uuid) return;
		const request = new AbortController();
		void load(uuid, request.signal);
		return () => {
			request.abort();
			pendingRender?.abort();
		};
	});
</script>

<svelte:head>
	<title>{(dashboard?.name ? dashboardText(dashboard.name) : null) ?? irisT("Dashboard", $irisLocale)}</title>
</svelte:head>

<TooltipProvider>
	<div class="mx-auto flex w-full max-w-[1920px] flex-col gap-6 px-6 py-6 xl:px-10 2xl:px-14">
		<header class="flex items-end justify-between">
			<div class="flex flex-col gap-1">
				<a
					href="/dashboards"
					class="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
				>
					<ArrowLeftIcon class="size-3" /> {irisT("All dashboards", $irisLocale)}
				</a>
				<h1 class="text-3xl font-semibold tracking-tight">{(dashboard?.name ? dashboardText(dashboard.name) : null) ?? '…'}</h1>
				{#if dashboard?.description}
					<p class="text-sm text-muted-foreground">{dashboardText(dashboard.description)}</p>
				{/if}
			</div>
			{#if dashboard && !dashboard.is_system}
				<Button variant="outline" onclick={() => goto(`/dashboards/${uuid}/edit`)}>
					<Edit2Icon class="size-4" />
					{irisT("Edit", $irisLocale)}
				</Button>
			{/if}
		</header>

		<Card class="border-border/50 bg-gradient-to-br from-card to-muted/30">
			<CardHeader class="pb-3">
				<CardTitle class="text-sm">{irisT("Filters", $irisLocale)}</CardTitle>
			</CardHeader>
			<CardContent class="flex flex-col gap-3">
				<div class="flex flex-wrap items-end gap-3">
					<div class="flex flex-col gap-1">
						<Label for="start">{irisT("Start", $irisLocale)}</Label>
						<Input id="start" type="datetime-local" bind:value={filterStart} />
					</div>
					<div class="flex flex-col gap-1">
						<Label for="end">{irisT("End", $irisLocale)}</Label>
						<Input id="end" type="datetime-local" bind:value={filterEnd} />
					</div>
					{#if owners}
						<CompletionOwnerSelect {owners} value={ownerId} onChange={(id) => (ownerId = id)} />
					{/if}
					<Button onclick={render}>{irisT("Apply", $irisLocale)}</Button>
					<Button variant="outline" onclick={resetFilters}>{irisT("Reset", $irisLocale)}</Button>
				</div>
				<div class="flex flex-col gap-1.5">
					<span class="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
						{irisT("Preset ranges", $irisLocale)}
					</span>
					<div class="flex flex-wrap gap-1.5">
						{#each TIME_PRESETS as preset (preset.label)}
							<button
								type="button"
								class="rounded-full border border-primary/30 bg-primary/5 px-3 py-1 text-xs text-primary transition hover:bg-primary/10 hover:shadow-sm"
								onclick={() => applyPreset(preset.minutes)}
							>
								{preset.label}
							</button>
						{/each}
					</div>
				</div>
			</CardContent>
		</Card>

		{#if error}
			<div
				class="rounded border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
			>
				{error}
			</div>
		{/if}

		{#snippet helpBubble(text: string)}
			<Tooltip>
				<TooltipTrigger>
					<span
						class="inline-flex size-4 items-center justify-center rounded-full text-muted-foreground/70 transition hover:bg-muted hover:text-foreground"
						aria-label={irisT("Definition", $irisLocale)}
					>
						<HelpCircleIcon class="size-3.5" />
					</span>
				</TooltipTrigger>
				<TooltipContent class="max-w-xs text-xs leading-relaxed">
					{text}
				</TooltipContent>
			</Tooltip>
		{/snippet}

		{#snippet widgetCard(widget: RenderedWidget)}
			{@const help = widgetHelp(widget)}
			{#if widget.chart_type === 'number' || widget.chart_type === 'percentage'}
				{@const kpiColor = resolveKpiColor(widget) ?? 'hsl(var(--primary))'}
				<Card
					class="{sizeClass(
						widget
					)} hover:shadow-elevation-4 group relative overflow-hidden border-border/50 transition-all duration-200 hover:-translate-y-0.5"
				>
					<div
						class="pointer-events-none absolute inset-x-0 top-0 h-1 opacity-70"
						style="background-color: {kpiColor};"
					></div>
					<CardHeader class="pb-1 pt-4">
						<CardTitle
							class="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground"
						>
							<span>{dashboardText(widget.name)}</span>
							{#if help}{@render helpBubble(help)}{/if}
						</CardTitle>
					</CardHeader>
					<CardContent
						class="pb-5 text-3xl font-bold tabular-nums tracking-tight"
						style="color: {kpiColor};"
					>
						{widget.error ? '—' : formatValue(widget)}
					</CardContent>
				</Card>
			{:else if widget.error}
				<Card
					class={`${sizeClass(widget)} hover:shadow-elevation-3 border-destructive/30 transition-shadow`}
				>
					<CardHeader>
						<CardTitle class="flex items-center gap-1.5">
							<span>{dashboardText(widget.name)}</span>
							{#if help}{@render helpBubble(help)}{/if}
						</CardTitle>
					</CardHeader>
					<CardContent class="text-sm text-destructive">{widget.error}</CardContent>
				</Card>
			{:else if widget.computed === RESPONSE_METRIC && !(widget.rows?.length || widget.labels?.length)}
				<Card class={sizeClass(widget)}>
					<CardHeader><CardTitle class="text-sm">{widget.name}</CardTitle></CardHeader>
					<CardContent class="text-sm text-muted-foreground">
						{irisT("No closed or escalated alerts with a recorded owner match these filters.", $irisLocale)}
					</CardContent>
				</Card>
			{:else if widget.chart_type === 'table'}
				<Card class="{sizeClass(widget)} hover:shadow-elevation-4 transition-shadow duration-200">
					<CardHeader>
						<CardTitle class="flex items-center gap-1.5">
							<span>{dashboardText(widget.name)}</span>
							{#if help}{@render helpBubble(help)}{/if}
						</CardTitle>
					</CardHeader>
					<CardContent class="max-h-[480px] overflow-auto">
						<WidgetTable
							groupHeaders={widget.computed === RESPONSE_METRIC ? widget.group_headers?.map((h) => irisT(h, $irisLocale)) : widget.group_headers}
							valueHeaders={widget.computed === RESPONSE_METRIC ? widget.value_headers?.map((h) => irisT(h, $irisLocale)) : widget.value_headers}
							groupKeys={widget.group_keys}
							valueKeys={widget.value_keys}
							rows={widget.rows as never}
							totals={widget.totals}
							totalLabel={widget.total_label}
							defaultSort={((widget.options ?? {}) as Record<string, unknown>)
								.default_sort as never}
							rowLink={parseWidgetRowLink(
								((widget.options ?? {}) as Record<string, unknown>).row_link
							)}
						/>
					</CardContent>
				</Card>
			{:else}
				<Card class="{sizeClass(widget)} hover:shadow-elevation-4 transition-shadow duration-200">
					<CardHeader>
						<CardTitle class="flex items-center gap-1.5">
							<span>{dashboardText(widget.name)}</span>
							{#if help}{@render helpBubble(help)}{/if}
						</CardTitle>
					</CardHeader>
					<CardContent>
						<Chart
							type={(widget.chart_type as 'bar' | 'line' | 'pie' | 'timechart') ?? 'bar'}
							labels={(widget.labels ?? widget.display_labels ?? []).map(dashboardText)}
							duration={widget.computed === RESPONSE_METRIC}
							datasets={widget.computed === RESPONSE_METRIC
								? (widget.datasets ?? []).map((s) => ({ ...s, label: irisT(s.label, $irisLocale) }))
								: widget.datasets ?? []}
							color={widgetColor(widget)}
							palette={widgetPalette(widget)}
						/>
					</CardContent>
				</Card>
			{/if}
		{/snippet}

		{#if loading}
			<p class="text-sm text-muted-foreground">{irisT("Loading…", $irisLocale)}</p>
		{:else if renderedSections.length > 0}
			{#each renderedSections as section, sIdx (section.id ?? sIdx)}
				<section class="flex flex-col gap-3">
					{#if section.title || section.description}
						<header
							class={`flex flex-col gap-0.5 ${section.show_divider && sIdx > 0 ? 'border-t pt-4' : ''}`}
						>
							{#if section.title}
								<h2 class="text-lg font-semibold">{dashboardText(section.title)}</h2>
							{/if}
							{#if section.description}
								<p class="text-xs text-muted-foreground">{dashboardText(section.description)}</p>
							{/if}
						</header>
					{:else if section.show_divider && sIdx > 0}
						<hr class="border-t" />
					{/if}
					<div class="grid grid-cols-1 gap-4 md:grid-cols-6 lg:grid-cols-12 xl:gap-5">
						{#each section.widgets as widget, wIdx (wIdx)}
							{@render widgetCard(widget)}
						{/each}
					</div>
				</section>
			{/each}
		{:else}
			<div class="grid grid-cols-1 gap-4 md:grid-cols-6 lg:grid-cols-12 xl:gap-5">
				{#each widgets as widget, idx (idx)}
					{@render widgetCard(widget)}
				{/each}
			</div>
		{/if}
	</div>
</TooltipProvider>
