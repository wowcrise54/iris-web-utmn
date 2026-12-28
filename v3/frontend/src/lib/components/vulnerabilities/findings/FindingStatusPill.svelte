<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { Badge } from '$lib/components/ui/badge';
	import { cn } from '$lib/utils.js';
	import {
		findingStatusGroup,
		type RemediationStatus
	} from '$lib/services/vulnerabilities.service';
	import { REMEDIATION_STATUS_LABELS, STATUS_GROUP_CLASSES, labelOf } from '../labels';

	/** Remediation status, coloured by its group (open / fixed / dismissed). */
	let {
		status,
		class: className = ''
	}: {
		status: RemediationStatus | string;
		class?: string;
	} = $props();

	const group = $derived(findingStatusGroup(status));
</script>

<Badge class={cn('whitespace-nowrap', STATUS_GROUP_CLASSES[group], className)}>
	{irisT(labelOf(REMEDIATION_STATUS_LABELS, status), $irisLocale)}
</Badge>
