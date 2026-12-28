<!--
  Shown in place of a vulnerability page for users without
  `vulnerabilities_read`: nothing is fetched behind it.
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { ShieldOffIcon } from 'lucide-svelte';
</script>

<div
	class="mx-auto flex max-w-md flex-col items-center gap-2 px-5 py-16 text-center"
	data-testid="vulnerabilities-access-denied"
>
	<ShieldOffIcon class="h-8 w-8 text-muted-foreground" />
	<p class="text-sm font-medium">{irisT("You don't have permission to view vulnerabilities", $irisLocale)}</p>
	<p class="text-xs text-muted-foreground">
		{irisT("Ask an administrator for the", $irisLocale)} <code>vulnerabilities_read</code> {irisT("permission.", $irisLocale)}
	</p>
</div>
