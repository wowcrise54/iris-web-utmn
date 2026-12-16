<script lang="ts">
	import { SparklesIcon } from 'lucide-svelte';
	import * as Popover from '$lib/components/ui/popover';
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

{#if latest}
	{#if compact}
		<span class="text-xs font-medium">✦ {label(latest)} {counts(latest)}</span>
	{:else}
		<Popover.Root>
			<Popover.Trigger
				class="inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs font-medium hover:bg-muted"
				title={ru ? 'История автоанализа Yuki' : 'Yuki assessment history'}
			>
				<SparklesIcon size={14} /> {label(latest)} {counts(latest)}
			</Popover.Trigger>
			<Popover.Content class="max-h-80 w-80 overflow-y-auto text-xs">
				<strong>{ru ? 'Автоанализ Yuki' : 'Yuki assessments'}</strong>
				<p class="mb-2 text-muted-foreground">{ru ? 'Оценка модели. Статус оповещения не меняется.' : 'Model estimate. Alert status is unchanged.'}</p>
				{#each runs as run (run.id)}
					<div class="space-y-1 border-t py-2">
						<b>{run.tp == null ? label(run) : 'TP ' + run.tp + '% · FP ' + (100 - run.tp) + '%'}</b>
						<div class="text-muted-foreground">{new Date(run.updated).toLocaleString($locale)} · {run.model ?? 'Yuki'}</div>
						{#if run.coverage}
							<p>{counts(run)}
								{#if run.coverage.partial}{ru ? ' · Неполная загрузка' : ' · Partial collection'}{/if}
								{#if run.coverage.truncated}{ru ? ' · Часть текста событий не вошла в запрос' : ' · Event text truncated for the model'}{/if}
							</p>
						{/if}
						{#if run.state === 'unknown' && !run.reason}
							<p>{ru ? 'Причина не сохранена для этого запуска.' : 'No reason recorded for this run.'}</p>
						{/if}
						{#if run.reason}<p class="whitespace-pre-wrap break-words">{run.reason}</p>{/if}
					</div>
				{/each}
			</Popover.Content>
		</Popover.Root>
	{/if}
{/if}
