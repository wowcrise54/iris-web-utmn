<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { getContext } from 'svelte';
	import { RotateCwIcon, SaveIcon, UploadIcon } from 'lucide-svelte';
	import { DATASTORE_CTX, type DatastoreContext } from '$lib/contexts/datastore.context';
	import * as Dialog from '$lib/components/ui/dialog';
	import { Button } from '$lib/components/ui/button';
	import { Input } from '$lib/components/ui/input';
	import { Textarea } from '$lib/components/ui/textarea';
	import { Checkbox } from '$lib/components/ui/checkbox';
	import { toast } from '$lib/stores/toast.store';
	import type { DataStoreFile } from '$lib/types/resources/datastore';

	type Props = {
		open: boolean;
		file: DataStoreFile | null;
		onOpenChange: (open: boolean) => void;
	};

	let { open = $bindable(), file, onOpenChange }: Props = $props();

	const datastore = getContext<DatastoreContext>(DATASTORE_CTX);
	// IOC / evidence flags and the encryption password only exist on cases.
	const isCase = $derived(datastore.kind === 'case');

	let filename = $state('');
	let description = $state('');
	let tags = $state('');
	let password = $state('');
	let isIoc = $state(false);
	let isEvidence = $state(false);
	let replaceFile = $state<File | null>(null);
	let isSaving = $state(false);

	const close = () => onOpenChange(false);

	$effect(() => {
		if (open && file) {
			filename = file.file_original_name;
			description = file.file_description ?? '';
			tags = file.file_tags ?? '';
			password = file.file_password ?? '';
			isIoc = !!file.file_is_ioc;
			isEvidence = !!file.file_is_evidence;
			replaceFile = null;
		}
		if (!open) isSaving = false;
	});

	const save = async () => {
		if (!file) return;
		if (!filename.trim()) {
			toast({ title: irisT("Filename is required", $irisLocale), variant: 'destructive' });
			return;
		}

		isSaving = true;
		try {
			const updated = await datastore.updateFile(
				file.file_id,
				{
					file_original_name: filename.trim(),
					file_description: description,
					file_tags: tags,
					...(isCase && {
						file_password: password,
						file_is_ioc: isIoc,
						file_is_evidence: isEvidence
					})
				},
				replaceFile ?? undefined
			);
			if (!updated) throw new Error('Save failed');
			toast({ title: irisT("File updated", $irisLocale), variant: 'success' });
			close();
		} catch (err) {
			const message = err instanceof Error ? err.message : 'Unknown error';
			toast({ title: irisT("Save failed", $irisLocale), description: message, variant: 'destructive' });
		} finally {
			isSaving = false;
		}
	};
</script>

<Dialog.Root bind:open onOpenChange={(next) => (!next ? close() : null)}>
	<Dialog.Content class="flex max-h-[90vh] max-w-[640px] flex-col gap-0 overflow-hidden p-0">
		<Dialog.Header class="shrink-0 border-b px-6 py-4">
			<Dialog.Title class="text-base font-medium">{irisT("Edit file metadata", $irisLocale)}</Dialog.Title>
		</Dialog.Header>

		<div class="min-h-0 flex-1 space-y-4 overflow-auto px-6 py-5">
			<div>
				<label for="ds-edit-name" class="text-sm font-medium">{irisT("Filename", $irisLocale)}</label>
				<Input id="ds-edit-name" bind:value={filename} class="mt-1" />
			</div>

			<div>
				<label for="ds-edit-desc" class="text-sm font-medium">{irisT("Description", $irisLocale)}</label>
				<Textarea id="ds-edit-desc" bind:value={description} class="mt-1" />
			</div>

			<div class="grid grid-cols-1 gap-3 md:grid-cols-2">
				<div>
					<label for="ds-edit-tags" class="text-sm font-medium">{irisT("Tags", $irisLocale)}</label>
					<Input id="ds-edit-tags" bind:value={tags} placeholder={irisT("comma,separated", $irisLocale)} class="mt-1" />
				</div>
				{#if isCase}
					<div>
						<label for="ds-edit-password" class="text-sm font-medium">{irisT("Encryption password", $irisLocale)}</label>
						<Input id="ds-edit-password" bind:value={password} class="mt-1" />
					</div>
				{/if}
			</div>

			{#if isCase}
				<div class="flex flex-wrap items-center gap-4 text-sm">
					<label class="flex items-center gap-2">
						<Checkbox bind:checked={isIoc} />
						<span>{irisT("Mark as IOC", $irisLocale)}</span>
					</label>
					<label class="flex items-center gap-2">
						<Checkbox bind:checked={isEvidence} />
						<span>{irisT("Mark as Evidence", $irisLocale)}</span>
					</label>
				</div>
			{/if}

			<div class="rounded-lg border border-dashed bg-muted/30 p-3">
				<label class="flex cursor-pointer items-center gap-2 text-sm">
					<UploadIcon size={14} class="text-muted-foreground" />
					<input
						type="file"
						class="hidden"
						onchange={(e) =>
							(replaceFile = (e.currentTarget as HTMLInputElement).files?.[0] ?? null)}
					/>
					<span class="text-muted-foreground">
						{replaceFile ? `Replacement: ${replaceFile.name}` : irisT("Optionally replace file contents", $irisLocale)}
					</span>
					<span class="ml-auto text-xs underline">{irisT("Choose", $irisLocale)}</span>
				</label>
			</div>
		</div>

		<div class="flex shrink-0 items-center justify-end gap-2 border-t px-6 py-4">
			<Button variant="outline" disabled={isSaving} onclick={close}>{irisT("Cancel", $irisLocale)}</Button>
			<Button disabled={isSaving} onclick={save}>
				{#if isSaving}
					<RotateCwIcon class="h-4 w-4 animate-spin" />
					{irisT("Saving...", $irisLocale)}{:else}
					<SaveIcon class="h-4 w-4" />
					{irisT("Save changes", $irisLocale)}{/if}
			</Button>
		</div>
	</Dialog.Content>
</Dialog.Root>
