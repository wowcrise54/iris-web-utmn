<script lang="ts">
	import { getContext, untrack } from 'svelte';
	import { page } from '$app/state';
	import { ChevronRightIcon, SearchIcon, ZapIcon } from 'lucide-svelte';
	import { Button } from '$lib/components/ui/button';
	import * as Dialog from '$lib/components/ui/dialog';
	import { CASE_ACCESS_CTX, type CaseAccessContext } from '$lib/contexts/case-access.context.svelte';
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	import { ApiService } from '$lib/services/api.service';
	import { formatDateTime } from '$lib/utils/time-formatter';

	type Event = {
		alert_id: number; alert_title: string; event_id: string; asset: string;
		time?: string | number | null; host?: string | null; text?: string | null;
		details?: Record<string, string | number | boolean>;
	};
	type EventList = {
		events: Event[]; execution_enabled: boolean; module_active: boolean;
		linked_alerts: number; matched_alerts: number; saved_events: number;
	};
	type Action = {
		module: string; action: string; title: string; agent: string; hostname: string;
		parameters: Record<string, string | number | boolean>; confirmation: string;
	};
	type Result = { status: 'success' | 'failure' | 'unknown'; reason: string };

	const locale = useLocale();
	const t = (ru: string, en: string) => $locale === 'ru' ? ru : en;
	const access = getContext<CaseAccessContext>(CASE_ACCESS_CTX);
	const endpoint = $derived(`/cases/${page.params.case_id}/edr`);
	let events = $state<Event[]>([]);
	let summary = $state<EventList | null>(null);
	let enabled = $state(false);
	let selection = $state('');
	let actions = $state<Action[] | null>(null);
	let actionIndex = $state('');
	let pickerOpen = $state(false);
	let query = $state('');
	const modules: Record<string, [string, string]> = {
		proc_terminator: ['Завершение процессов', 'Process termination'],
		file_remover: ['Удаление файлов', 'File removal'],
		host_isolator: ['Изоляция узла', 'Host isolation'],
		ip_blocker: ['Блокировка IP-адресов', 'IP blocking'],
		domain_sinkholer: ['Блокировка доменов', 'Domain blocking']
	};
	const groups = $derived.by(() => {
		const term = query.trim().toLocaleLowerCase();
		const byModule = new Map<string, { index: string; action: Action; values: string }[]>();
		for (const [index, action] of (actions ?? []).entries()) {
			const values = Object.values(action.parameters).map(String).join(' · ');
			const label = modules[action.module] ? t(...modules[action.module]) : action.module;
			if (!`${label} ${action.title} ${values}`.toLocaleLowerCase().includes(term)) continue;
			const row = { index: String(index), action, values };
			const group = byModule.get(action.module);
			if (group) group.push(row);
			else byModule.set(action.module, [row]);
		}
		return [...new Set([...Object.keys(modules), ...byModule.keys()])].flatMap(module => {
			const rows = byModule.get(module);
			return rows ? [{ module, title: modules[module] ? t(...modules[module]) : module, rows }] : [];
		});
	});
	const preview = $derived(actionIndex === '' ? undefined : actions?.[Number(actionIndex)]);
	let result = $state<Result | null>(null);
	let confirmed = $state(false);
	let busy = $state(true);
	let error = $state('');
	const selected = $derived(events.find(event => key(event) === selection));
	const key = (event: Event) => `${event.alert_id}/${event.event_id}`;
	const timestamp = (event: Event) => typeof event.time === 'number'
		? event.time : Date.parse(event.time ?? '') || 0;
	const detailGroups: { label: [string, string]; fields: string[] }[] = [
		{ label: ['Субъект', 'Subject'], fields: ['subject.account.name', 'subject.process.name', 'subject.process.id', 'subject.process.fullpath'] },
		{ label: ['Действие', 'Action'], fields: ['action'] },
		{ label: ['Объект', 'Object'], fields: ['object.account.name', 'object.process.name', 'object.process.id', 'object.process.fullpath', 'object.name', 'object.fullpath'] },
		{ label: ['Статус', 'Status'], fields: ['status'] },
		{ label: ['Источник', 'Source'], fields: ['event_src.ip', 'event_src.title', 'event_src.subsys', 'msgid'] }
	];

	function selectEvent(event: Event) {
		if (selection === key(event)) return;
		selection = key(event);
		actions = null;
		actionIndex = '';
		pickerOpen = false;
		confirmed = false;
		result = null;
		error = '';
	}

	async function list(url: string) {
		events = [];
		summary = null;
		enabled = false;
		selection = '';
		actions = null;
		actionIndex = '';
		pickerOpen = false;
		query = '';
		result = null;
		error = '';
		confirmed = false;
		busy = true;
		try {
			const res = await ApiService.get<EventList>(url);
			if (url !== endpoint) return;
			if (res.ok && res.data && typeof res.data === 'object') {
				events = [...res.data.events].sort((a, b) => timestamp(b) - timestamp(a));
				selection = events.length ? key(events[0]) : '';
				if (typeof res.data.linked_alerts === 'number') summary = res.data;
				enabled = res.data.execution_enabled;
			} else error = res.error?.message ?? t('Не удалось загрузить события', 'Could not load events');
		} finally {
			if (url === endpoint) busy = false;
		}
	}

	$effect(() => {
		const url = endpoint;
		untrack(() => void list(url));
	});

	async function discover() {
		if (!selected || busy) return;
		const url = endpoint;
		busy = true;
		error = '';
		actions = null;
		actionIndex = '';
		query = '';
		result = null;
		confirmed = false;
		try {
			const res = await ApiService.get<{ actions: Action[] }>(`${url}/${key(selected)}`);
			if (url !== endpoint) return;
			if (res.ok && res.data && typeof res.data === 'object') {
				actions = res.data.actions ?? [];
				pickerOpen = actions.length > 0;
			}
			else error = res.error?.message ?? t('Не удалось получить действия EDR', 'Could not load EDR actions');
		} finally {
			if (url === endpoint) busy = false;
		}
	}

	async function execute() {
		if (!preview?.action || !confirmed || busy || !enabled || !access.canEdit()) return;
		const url = endpoint;
		const confirmation = preview.confirmation;
		busy = true;
		error = '';
		confirmed = false;
		actions = null;
		actionIndex = '';
		try {
			const res = await ApiService.post<Result>(url, { confirmed: true, confirmation });
			if (url !== endpoint) return;
			if (res.ok && res.data && typeof res.data === 'object') result = res.data;
			else error = res.error?.message ?? t('Проверьте историю кейса', 'Check case activity');
		} finally {
			if (url === endpoint) busy = false;
		}
	}
</script>

<section class="mx-auto max-w-screen-2xl space-y-5 p-4 sm:p-6" aria-busy={busy}>
	<h1 class="text-xl font-semibold">{t('Реагирование', 'Response')}</h1>
	{#if summary}
		<dl class="flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground">
			<div><dt>{t('Связанные алёрты', 'Linked alerts')}</dt><dd>{summary.linked_alerts}</dd></div>
			<div><dt>{t('Алёрты из текущего MaxPatrol', 'Alerts from the current MaxPatrol source')}</dt><dd>{summary.matched_alerts}</dd></div>
			<div><dt>{t('Сохранённые события MaxPatrol', 'Saved MaxPatrol events')}</dt><dd>{summary.saved_events}</dd></div>
			<div><dt>{t('События с сопоставленным активом', 'Events with a matching asset')}</dt><dd>{events.length}</dd></div>
		</dl>
	{/if}
	{#if events.length}
		<div class="grid overflow-hidden rounded-md border lg:grid-cols-[minmax(0,1fr)_19rem]">
			<div class="max-h-[60vh] overflow-auto">
				<table class="w-full min-w-[32rem] table-fixed text-left text-xs" aria-label={irisT('MaxPatrol events', $locale)}>
					<thead class="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
						<tr>
							<th class="w-36 px-3 py-2 font-medium" scope="col" aria-sort="descending">{t('Время', 'Time')}</th>
							<th class="w-44 px-3 py-2 font-medium" scope="col">{t('Узел', 'Host')}</th>
							<th class="px-3 py-2 font-medium" scope="col">{t('Описание', 'Description')}</th>
						</tr>
					</thead>
					<tbody>
						{#each events as event (key(event))}
							<tr class={`relative border-b last:border-b-0 focus-within:ring-2 focus-within:ring-inset focus-within:ring-ring hover:bg-muted/70 ${selection === key(event) ? 'bg-blue-500/10' : ''}`}>
								<td class="whitespace-nowrap px-3 py-2 tabular-nums">{formatDateTime(event.time) || '—'}</td>
								<td class="truncate px-3 py-2 text-blue-700 dark:text-blue-300" title={event.host || event.asset}>{event.host || event.asset}</td>
								<td class="px-3 py-2">
									<button type="button" class="block w-full truncate text-left outline-none after:absolute after:inset-0"
										disabled={busy} aria-pressed={selection === key(event)}
										title={event.text || event.alert_title} onclick={() => selectEvent(event)}>
										{event.text || event.alert_title}
									</button>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if selected}
				<aside class="space-y-3 border-t bg-card p-3 text-xs lg:max-h-[60vh] lg:overflow-y-auto lg:border-l lg:border-t-0"
					aria-label={irisT('Event details', $locale)}>
					<div>
						<h2 class="text-sm font-semibold">{t('Детали события', 'Event details')}</h2>
						<p class="mt-1 break-words">{selected.text || selected.alert_title}</p>
					</div>
					<Button size="sm" disabled={busy} onclick={discover}>
						<ZapIcon class="size-4" aria-hidden="true" />
						{t('Реагировать', 'Respond')}
					</Button>
					<dl class="divide-y border-y">
						<div class="grid grid-cols-[5rem_minmax(0,1fr)] gap-2 py-2">
							<dt class="font-medium">{t('Узел', 'Host')}</dt>
							<dd class="break-all">{selected.host || selected.asset}</dd>
						</div>
						{#each detailGroups as group}
							{@const fields = group.fields.filter(field => selected?.details?.[field] !== undefined)}
							{#if fields.length}
								<div class="grid grid-cols-[5rem_minmax(0,1fr)] gap-2 py-2">
									<dt class="font-medium">{t(...group.label)}</dt>
									<dd class="space-y-1">
										{#each fields as field (field)}
											<div class="break-all">
												<span class="text-muted-foreground">{field}</span>
												<div>{String(selected.details?.[field])}</div>
											</div>
										{/each}
									</dd>
								</div>
							{/if}
						{/each}
					</dl>
					<p class="break-all text-muted-foreground">#{selected.alert_id} · {selected.event_id}</p>
				</aside>
			{/if}
		</div>
	{:else if !busy && !error}
		<p class="text-sm text-muted-foreground">
			{#if summary && !summary.linked_alerts}
				{t('К кейсу не привязаны алёрты.', 'No alerts are linked to this case.')}
			{:else if summary && !summary.module_active}
				{t('Модуль MaxPatrol SIEM выключен.', 'The MaxPatrol SIEM module is disabled.')}
			{:else if summary && !summary.matched_alerts}
				{t('Среди привязанных алёртов нет импортированных из текущего источника MaxPatrol SIEM.', 'None of the linked alerts were imported from the current MaxPatrol SIEM source.')}
			{:else if summary && !summary.saved_events}
				{t('В алёртах MaxPatrol ещё нет сохранённых событий.', 'The MaxPatrol alerts have no saved events yet.')}
			{:else}
				{t('Для поиска агента нужны ID события и сопоставленный актив.', 'Agent discovery requires an event ID and a matching asset.')}
			{/if}
		</p>
	{/if}

	{#if actions?.length}
		<Dialog.Root bind:open={pickerOpen}>
			<Dialog.Trigger class="ml-2 rounded-md border px-3 py-2 text-sm hover:bg-muted"
				onclick={() => { query = ''; }}>
				{t('Выбрать действие', 'Select an action')}
			</Dialog.Trigger>
			<Dialog.Content class="max-h-[90dvh] w-[calc(100%_-_1rem)] max-w-3xl grid-rows-[auto_auto_minmax(0,1fr)] gap-0 overflow-hidden p-0">
				<Dialog.Header class="border-b px-4 py-4 pr-12 text-left">
					<Dialog.Title class="text-xl font-bold">{t('Реагирование', 'Response')}</Dialog.Title>
					<Dialog.Description class="sr-only">
						{t('Выберите доступную команду EDR для события.', 'Choose an available EDR action for the event.')}
					</Dialog.Description>
				</Dialog.Header>
				<div class="border-b px-4 py-3">
					<label class="flex items-center gap-2 rounded-md border bg-background px-3 focus-within:ring-2 focus-within:ring-ring">
						<SearchIcon class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
						<span class="sr-only">{t('Название действия', 'Action name')}</span>
						<input type="search" bind:value={query} class="h-9 min-w-0 flex-1 bg-transparent text-sm outline-none"
							placeholder={t('Название действия', 'Action name')} />
					</label>
				</div>
				<div class="min-h-0 overflow-y-auto pb-3">
				{#each groups as group (group.module)}
					<h3 class="px-4 pb-1 pt-3 text-base font-semibold">{group.title}</h3>
					<ul>
						{#each group.rows as row (row.index)}
							<li>
								<button type="button" aria-pressed={actionIndex === row.index}
									class="group flex w-full items-start gap-2 px-4 py-2 text-left text-sm leading-6 hover:bg-blue-500/10 focus-visible:bg-blue-500/15 focus-visible:outline-none aria-pressed:bg-blue-500/15"
									onclick={() => { actionIndex = row.index; confirmed = false; pickerOpen = false; }}>
									<ChevronRightIcon class="mt-1 size-4 shrink-0 text-muted-foreground opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 group-aria-pressed:opacity-100" aria-hidden="true" />
									<span class="min-w-0 break-words">{row.action.title}
										<span class="text-muted-foreground">{row.values}</span>
									</span>
								</button>
							</li>
						{/each}
					</ul>
				{:else}
					<p role="status" class="px-4 py-4 text-sm text-muted-foreground">
						{t('Действия не найдены.', 'No matching actions.')}
					</p>
				{/each}
				</div>
			</Dialog.Content>
		</Dialog.Root>
	{:else if actions}
		<p role="status">{t('Для этого события агент не предоставил применимых действий.', 'The agent returned no applicable actions for this event.')}</p>
	{/if}
	{#if preview}
		<div class="space-y-4 rounded-md border p-4">
			<h2 class="font-medium">{preview.title}</h2>
			<dl class="space-y-2 text-sm">
				<div><dt>{t('Узел EDR', 'EDR endpoint')}</dt><dd class="break-all font-mono">{preview.hostname} · {preview.agent}</dd></div>
				{#each Object.entries(preview.parameters) as [field, value] (field)}
					<div><dt>{field}</dt><dd class="break-all font-mono">{String(value)}</dd></div>
				{/each}
			</dl>
			{#if enabled && access.canEdit()}
				<label class="flex items-center gap-2 text-sm">
					<input type="checkbox" bind:checked={confirmed} />
					{t('Подтверждаю выбранное действие на указанном узле', 'I confirm the selected action on this endpoint')}
				</label>
				<Button variant="destructive" disabled={!confirmed || busy} onclick={execute}>{t('Выполнить действие', 'Execute action')}</Button>
			{:else if !enabled}
				<p class="text-sm text-muted-foreground">{t('Выполнение действий EDR отключено в настройках модуля MaxPatrol SIEM.', 'EDR execution is disabled in the MaxPatrol SIEM module settings.')}</p>
			{/if}
		</div>
	{/if}
	{#if busy}<p role="status" class="text-sm">{t('Ожидание ответа…', 'Waiting for a response…')}</p>{/if}
	{#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
	{#if result}
		<p role="status" class="break-words text-sm">
			{result.status === 'success' ? t('EDR подтвердил выполнение.', 'EDR confirmed execution.')
				: result.status === 'failure' ? t('EDR сообщил об ошибке.', 'EDR reported a failure.')
				: t('Результат выполнения неизвестен. Проверьте EDR перед повтором.', 'The outcome is unknown. Check EDR before retrying.')}
			{result.reason}
		</p>
	{/if}
</section>
