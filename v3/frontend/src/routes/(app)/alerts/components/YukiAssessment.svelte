<script lang="ts">
	import { SparklesIcon } from 'lucide-svelte';
	import { useLocale } from '$lib/i18n/context';
	import { AlertService } from '$lib/services/alerts.service';
	import type { Alert } from '$lib/types/resources/alert';

	let { alert, compact = false }: { alert: Alert; compact?: boolean } = $props();
	const locale = useLocale();
	const ru = $derived($locale === 'ru');
	type Run = NonNullable<Alert['yuki_runs']>[number];
	let runs = $derived(alert.yuki_runs ?? []);
	const latest = $derived(runs[0]);

	function counts(run: Run) {
		const c = run.coverage;
		if (c?.received == null) return '';
		const total = c.total ?? '?';
		return (c.partial ? '⚠ ' : '') + (ru ? `Получено ${c.received} из ${total}` : `Received ${c.received} of ${total}`);
	}

	function label(run: Run) {
		if (run.state === 'done' && run.tp != null) {
			return run.tp >= 50 ? 'TP ' + run.tp + '%' : 'FP ' + (100 - run.tp) + '%';
		}
		switch (run.state) {
			case 'queued': return ru ? 'В очереди' : 'Queued';
			case 'running': return ru ? 'Анализ…' : 'Analyzing…';
			case 'unknown': return ru ? 'Недостаточно данных' : 'Insufficient data';
			case 'budget': return ru ? 'Лимит токенов' : 'Token limit';
			case 'cancelled': return ru ? 'Отменено' : 'Cancelled';
			default: return ru ? 'Ошибка анализа' : 'Analysis failed';
		}
	}

	$effect(() => {
		if (!latest || !['queued', 'running'].includes(latest.state)) return;
		const id = alert.alert_id;
		let active = true;
		let busy = false;
		const timer = setInterval(async () => {
			if (document.hidden || busy) return;
			busy = true;
			try {
				const response = await AlertService.get(id);
				if (active && response.ok && response.data && typeof response.data !== 'string' && response.data.yuki_runs) {
					runs = response.data.yuki_runs;
				}
			} catch {
				// Retry transient connection failures on the next tick.
			} finally {
				busy = false;
			}
		}, 15000);
		return () => { active = false; clearInterval(timer); };
	});
</script>

{#snippet result(run: Run)}
	<div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
		<strong class="text-sm">
			{#if run.tp == null}
				{label(run)}
			{:else if run.tp === 50}
				{ru ? 'Равные вероятности' : 'Equal likelihood'}
			{:else if run.tp > 50}
				{ru ? 'Вероятно истинное срабатывание' : 'Likely true positive'}
			{:else}
				{ru ? 'Вероятно ложное срабатывание' : 'Likely false positive'}
			{/if}
		</strong>
		{#if run.tp != null}<span class="text-sm font-medium tabular-nums">TP {run.tp}% · FP {100 - run.tp}%</span>{/if}
	</div>
	{#if run.reason}
		<p class="whitespace-pre-wrap text-sm leading-relaxed [overflow-wrap:anywhere]">{run.reason}</p>
	{:else if run.state === 'unknown'}
		<p class="text-sm">{ru ? 'Причина не сохранена для этого запуска.' : 'No reason recorded for this run.'}</p>
	{/if}
	<div class="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
		{#if run.coverage?.received != null}<span>{counts(run)}</span>{/if}
		{#if run.coverage?.partial}<span>{ru ? 'Неполная загрузка' : 'Partial collection'}</span>{/if}
		{#if run.coverage?.truncated}<span>{ru ? 'Часть текста событий не вошла в запрос' : 'Event text truncated for the model'}</span>{/if}
		<span>{new Date(run.updated).toLocaleString($locale)}</span>
		{#if run.model}<span class="break-all">{run.model}</span>{/if}
	</div>
{/snippet}

{#if latest}
	{#if compact}
		<span class="text-xs font-medium">✦ {label(latest)} {counts(latest)}</span>
	{:else}
		<section class="mx-4 my-3 min-w-0 space-y-2 rounded-lg border bg-muted/30 p-4">
			<h3 class="flex items-center gap-2 text-sm font-semibold">
				<SparklesIcon size={16} /> {ru ? 'Итоговый вердикт Yuki' : 'Yuki verdict'}
			</h3>
			{@render result(latest)}
			{#if runs.length > 1}
				{#key alert.alert_id}
					<details class="border-t pt-2">
						<summary class="cursor-pointer text-xs font-medium">{ru ? 'Предыдущие анализы' : 'Previous assessments'} ({runs.length - 1})</summary>
						{#each runs.slice(1) as run (run.id)}
							<div class="mt-3 space-y-2 border-t pt-3">{@render result(run)}</div>
						{/each}
					</details>
				{/key}
			{/if}
		</section>
	{/if}
{/if}
