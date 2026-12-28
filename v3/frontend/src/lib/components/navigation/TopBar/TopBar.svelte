<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { page } from '$app/state';
	import { getContext, onMount } from 'svelte';
	import {
		BugIcon,
		ChevronDownIcon,
		LeafIcon,
		SparklesIcon,
		PlusIcon,
		RefreshCwIcon,
		WorkflowIcon
	} from 'lucide-svelte';
	import { runtimeConfig } from '$lib/stores/runtime-config.store.svelte';
	import { CHAT_PANEL_CTX, type ChatPanelContext } from '$lib/contexts/chat-panel.context.svelte';
	import { USER_CTX, type UserCtx } from '$lib/contexts/user-context.context.svelte';
	import BugReportDialog from '$lib/components/observability/BugReportDialog.svelte';
	import {
		Tooltip,
		TooltipContent,
		TooltipProvider,
		TooltipTrigger
	} from '$lib/components/ui/tooltip';
	import type { Case } from '$lib/types/resources/case';
	import { CASES_CTX } from '$lib/contexts/cases.context.svelte';
	import type { CasesContext } from '$lib/contexts/cases.context.svelte';
	import { goto } from '$app/navigation';
	import * as DropdownMenu from '$lib/components/ui/dropdown-menu';
	import ActionButton from './ActionButton.svelte';
	import NotificationBell from './NotificationBell.svelte';
	import RunWorkflowModal from './RunWorkflowModal.svelte';
	import SwitchContextModal from './SwitchContextModal.svelte';
	import TopBarSearch from './TopBarSearch.svelte';

	const cases = getContext<CasesContext>(CASES_CTX);
	// May be `undefined` on routes that don't mount the (app) layout
	// (unlikely — the topbar itself is only rendered under (app) — but
	// getContext returns undefined rather than throwing when the key
	// isn't set, so guard defensively).
	const chatPanel = getContext<ChatPanelContext | undefined>(CHAT_PANEL_CTX);
	const chatbotEnabled = $derived<boolean>(runtimeConfig.chatbot.enabled);
	const userCtx = getContext<UserCtx | undefined>(USER_CTX);
	// Manual runs need `ai_workflows_write`, as `POST /ai-workflows/<id>/run` does
	const canRunWorkflows = $derived<boolean>(
		runtimeConfig.aiWorkflowsEnabled && (userCtx?.can('ai_workflows_write') ?? false)
	);

	const case_id = $derived<number>(cases.currentCaseId());
	const currentCase = $derived<Case>(cases.currentCase());
	const currentCaseTitle = $derived<string>(currentCase?.case_name);
	const caseBasePath = $derived<string>(`/case/${case_id}`);
	const pathname = $derived<string>(page.url.pathname);

	let showGoToCase = $state(false);
	// The go-to-case <button>, handed to DropdownMenu.Content as an explicit
	// anchor — see the comment on the trigger below.
	let goToCaseTriggerEl = $state<HTMLElement | null>(null);
	let showSwitchContext = $state(false);
	let showBugReport = $state(false);
	let showRunWorkflow = $state(false);

	let caseNumber = $state<number | null>(null);

	const gotoCase = async () => {
		if (caseNumber !== null) {
			showGoToCase = false;
			await goto(`/case/${caseNumber}`);
		}
	};

	const switchContext = async (caseID: number) => {
		caseNumber = caseID;
		await gotoCase();
	};

	// Global Ctrl/Cmd + K → open the switch-context modal. Mirrors the
	// "command palette" affordance familiar from VS Code / Linear /
	// Slack — picking a case is the closest thing IRIS has to a top-
	// level palette right now. We claim the chord with preventDefault
	// because browsers default-bind it (Chrome focuses the address bar
	// with Ctrl+K).
	onMount(() => {
		const onKey = (e: KeyboardEvent) => {
			if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
				e.preventDefault();
				showSwitchContext = true;
			}
		};
		window.addEventListener('keydown', onKey);
		return () => window.removeEventListener('keydown', onKey);
	});

	const createCase = () => {
		cases.ui.showAddModal = true;
	};

	const topBarButtons = $derived([
		{
			icon: RefreshCwIcon,
			tooltip: irisT("Switch Context (Ctrl + K)", $irisLocale),
			action: () => (showSwitchContext = true)
		},
		...(canRunWorkflows
			? [{ icon: WorkflowIcon, tooltip: 'Run a workflow', action: () => (showRunWorkflow = true) }]
			: []),
		{ icon: PlusIcon, tooltip: 'Create Case', action: createCase },
		{ icon: BugIcon, tooltip: 'Report an issue', action: () => (showBugReport = true) }
	]);

	const caseButtons = [
		{ label: 'Summary', path: '' },
		{ label: 'Incident card', path: 'incident-card' },
		{ label: 'PT Sandbox', path: 'sandbox' },
		{ label: 'Incident response', path: 'response' },
		{ label: 'Notes', path: 'notes' },
		{ label: 'Assets', path: 'assets' },
		{ label: 'IOC', path: 'iocs' },
		{ label: 'Timeline', path: 'timeline' },
		{ label: 'Graph', path: 'graph' },
		{ label: 'Tasks', path: 'tasks' },
		{ label: 'Evidence', path: 'evidence' },
		{ label: 'Trackers', path: 'trackers' }
	];

	const isCaseButtonActive = (path: string) => {
		if (path === '') return pathname === caseBasePath || pathname === `${caseBasePath}/`;
		return (
			pathname.includes(`${caseBasePath}/${path}`) || pathname.includes(`${caseBasePath}/${path}/`)
		);
	};

	const activeCaseButton = $derived(
		caseButtons.find((b) => isCaseButtonActive(b.path)) ?? caseButtons[0]
	);
</script>

<!--
  Flex bar with three groups: case switcher (left, hugs left), case-section
  nav (centre, mx-auto), action cluster (right, hugs right). The
  `mx-auto` on the centre wrapper distributes whatever empty space is
  left between the title and the action cluster evenly into the margins
  on either side of the nav — so the nav appears optically centred in
  the *gap* between those two groups, which is what the user asked for
  (rather than centred in the full viewport). When the gap shrinks past
  the nav's intrinsic width, the `min-w-0 overflow-hidden` lets the
  inline strip yield gracefully and the dropdown variant takes over.

  The header is a size container so the tab strip switches on the bar's
  own width, not the viewport's — the sidebar beside it eats a variable
  share of the viewport depending on whether it is collapsed.
-->
<header
	style="background-color: hsl(var(--iris-blue));"
	class="shadow-elevation-1 flex max-h-14 min-h-14 items-center gap-3 px-3 text-white @container sm:px-5"
>
	{#if case_id !== null && pathname.startsWith('/case') && pathname !== '/cases'}
		<!--
		  Only the case number here: the case header right below already
		  carries the full name, and printing it twice cost the tab strip
		  the room it needs to stay inline on laptop widths. The full name
		  stays reachable through the tooltip.
		-->
		<button
			onclick={() => (showSwitchContext = true)}
			title={`${currentCaseTitle ?? ''} — Switch context (Ctrl + K)`}
			aria-label={irisT("Switch context, current case: {value1}", $irisLocale, { value1: (currentCaseTitle ?? `#${case_id}`) })}
			class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-white/15 bg-white/10 px-2.5 font-mono text-xs font-medium text-white transition-colors hover:bg-white/20"
		>
			#{case_id}
			<ChevronDownIcon size="14" class="opacity-70" />
		</button>

		<!--
		  Centre grid cell. Contains BOTH the inline tab strip (visible once
		  the bar is @[96rem] / 96rem wide) and the dropdown trigger (visible
		  below that). Both surfaces
		  live inside one wrapping `<div>` so they occupy a single grid
		  track regardless of which one is currently rendered — previously
		  they were siblings of the header itself, so the `<DropdownMenu.Root>`
		  element took up its own column and pushed the right-hand column
		  off-grid.

		  `min-w-0 overflow-hidden` lets the inline strip be clipped if the
		  viewport really can't fit it (rather than spilling into the next
		  cell); the dropdown variant takes over below `@[96rem]` where the strip
		  is hidden outright.
		-->
		<div class="mx-auto flex h-full min-w-0 items-stretch overflow-hidden">
			<nav
				class="hidden h-full min-w-0 items-stretch overflow-hidden @[96rem]:flex"
				aria-label={irisT("Case sections", $irisLocale)}
			>
				{#each caseButtons as button}
					{@const active = isCaseButtonActive(button.path)}
					<a
						href={button.path === '' ? caseBasePath : `${caseBasePath}/${button.path}`}
						class="group relative flex items-center whitespace-nowrap px-3 text-sm font-medium transition-colors {active
							? 'text-white'
							: irisT("text-white/65 hover:text-white", $irisLocale)}"
						aria-current={active ? 'page' : undefined}
					>
						{irisT(button.label, $irisLocale)}
						<span
							aria-hidden="true"
							class="pointer-events-none absolute inset-x-2 -bottom-px h-[2px] rounded-full transition-all {active
								? irisT("bg-white opacity-100", $irisLocale)
								: irisT("bg-white/50 opacity-0 group-hover:opacity-60", $irisLocale)}"
						></span>
					</a>
				{/each}
			</nav>

			<DropdownMenu.Root>
				<DropdownMenu.Trigger class="flex items-center @[96rem]:hidden">
					<span
						class="flex items-center gap-1 border-b-2 border-transparent px-2 py-1.5 text-sm font-medium text-white/85 transition-colors hover:text-white aria-expanded:border-white"
					>
						{irisT(activeCaseButton.label, $irisLocale)}
						<ChevronDownIcon size="14" />
					</span>
				</DropdownMenu.Trigger>
				<DropdownMenu.Content align="center" class="min-w-[180px]">
					{#each caseButtons as button}
						<DropdownMenu.Item
							onclick={() =>
								goto(button.path === '' ? caseBasePath : `${caseBasePath}/${button.path}`)}
						>
							{irisT(button.label, $irisLocale)}
						</DropdownMenu.Item>
					{/each}
				</DropdownMenu.Content>
			</DropdownMenu.Root>
		</div>
	{:else}
		<div class="flex min-w-0 flex-1 items-center justify-start gap-2">
			<DropdownMenu.Root
				open={showGoToCase}
				onOpenChange={(open: boolean) => (showGoToCase = open)}
			>
				<!--
				  One <button>, not three. DropdownMenu.Trigger and TooltipTrigger
				  each render a <button> of their own by default, so nesting them
				  (and a hand-written <button> between the two) produced markup the
				  HTML parser flattens into siblings — enough to desync hydration
				  for the entire page. `child` hands the tooltip's props down
				  instead of emitting a second element.

				  The catch: bits-ui resolves a floating layer's anchor through a
				  *context*, and <Tooltip> opens a floating root of its own. With
				  the menu trigger rendered inside the tooltip's subtree, its
				  anchor registers against the tooltip's root and the menu's root
				  never learns its trigger node — the content then positions
				  against a null reference and floating-ui parks it at
				  `translate(0, -200%)`, off screen. Hence `bind:ref` and the
				  explicit `customAnchor` on the content below.
				-->
				<TooltipProvider>
					<Tooltip>
						<TooltipTrigger>
							{#snippet child({ props })}
								<DropdownMenu.Trigger
									bind:ref={goToCaseTriggerEl}
									{...props}
									onclick={gotoCase}
									class="pt-1 transition-colors hover:text-white/80"
								>
									<LeafIcon size="16" />
								</DropdownMenu.Trigger>
							{/snippet}
						</TooltipTrigger>

						<TooltipContent align="center" side="top">{irisT("Switch Context", $irisLocale)}</TooltipContent>
					</Tooltip>
				</TooltipProvider>

				<DropdownMenu.Content align="start" customAnchor={goToCaseTriggerEl} class="p-4">
					<input
						placeholder={irisT("Go to case number #", $irisLocale)}
						type="number"
						class="rounded border px-4 py-2"
						bind:value={caseNumber}
					/>
					<button class="ml-2 hover:opacity-75" onclick={gotoCase}>{irisT("Go!", $irisLocale)}</button>
				</DropdownMenu.Content>
			</DropdownMenu.Root>

			<button
				onclick={() => (showSwitchContext = true)}
				class="min-w-0 truncate text-sm font-medium transition-colors hover:text-white/80"
			>
				{currentCaseTitle}
			</button>
		</div>
	{/if}

	<!--
	  Right cluster: search input + action buttons. Hugs the right edge of
	  the flex bar naturally because the centre nav's `mx-auto` absorbs
	  all leftover space into its margins. `min-w-0` lets the cluster
	  shrink if absolutely needed without distorting the centring.
	-->
	<div class="flex min-w-0 items-center gap-1">
		<!--
		  Global search lives at the right edge of the topbar so it stays
		  reachable from every page. It manages its own expand-on-hover
		  behaviour and renders the result dropdown anchored to itself.
		-->
		<TopBarSearch />

		<div class="mx-1 hidden h-5 w-px bg-white/15 sm:block" aria-hidden="true"></div>

		<NotificationBell />

		{#if chatbotEnabled && chatPanel}
			<ActionButton icon={SparklesIcon} tooltip={irisT("Yuki", $irisLocale)} action={() => chatPanel.toggle()} />
		{/if}

		{#each topBarButtons as topBarButton}
			<ActionButton
				icon={topBarButton.icon}
				tooltip={irisT(topBarButton.tooltip, $irisLocale)}
				action={topBarButton.action}
			/>
		{/each}
	</div>
</header>

<SwitchContextModal
	open={showSwitchContext}
	onConfirm={switchContext}
	onOpenChange={(openState) => (showSwitchContext = openState)}
/>

<BugReportDialog open={showBugReport} onOpenChange={(v) => (showBugReport = v)} />

{#if canRunWorkflows}
	<RunWorkflowModal
		bind:open={showRunWorkflow}
		entity={case_id !== null ? { type: 'case', id: case_id } : null}
	/>
{/if}
