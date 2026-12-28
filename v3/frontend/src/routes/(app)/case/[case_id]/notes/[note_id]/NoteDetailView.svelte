<!--
  Note detail panel. Renders the note header + the collaborative markdown
  editor for one note. Used by:
    - the note route page  (/case/:case_id/notes/:note_id)
    - the NoteDetailDialog (modal opened from mention chips)

  Save/draft/collab state lives here so the surrounding shell stays dumb.
-->
<script lang="ts">
	import { translate as irisT, useLocale } from '$lib/i18n/context';
	const irisLocale = useLocale();

	import { getContext } from 'svelte';
	import { CASE_NOTES_CTX, type CaseNotesContext } from '$lib/contexts/case-notes.context.svelte';
	import {
		CASE_ACCESS_CTX,
		type CaseAccessContext
	} from '$lib/contexts/case-access.context.svelte';
	import MarkDownEditor from '$lib/components/common/MarkDown/MarkDownEditor.svelte';
	import { toast } from '$lib/components/ui/toast';
	import NoteHeader from './note-header.svelte';
	import CustomAttributesTabWrapper from '$lib/components/common/CustomAttributes/CustomAttributesTab.svelte';
	import {
		ensureHasCustomAttributes,
		hasCustomAttributes
	} from '$lib/stores/custom-attributes.store.svelte';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import NoteMirrorBanner from './note-mirror-banner.svelte';
	import { editorLeaveReason, guardLeave } from '$lib/hooks/leave-guard';
	import {
		collectLockedFolderIds,
		firstUnlockedFolder,
		isMirroredNote,
		localCopyTitle,
		mirrorSourceUrl
	} from '$lib/utils/note-mirror';

	let {
		caseId,
		noteId,
		onAfterDelete,
		onLeaveReasonChange
	}: {
		caseId: number;
		noteId: number;
		onAfterDelete?: () => void;
		// For hosts that can close the view without a navigation (dialog)
		onLeaveReasonChange?: (reason: string | null) => void;
	} = $props();

	onMount(() => {
		void ensureHasCustomAttributes('note');
	});

	const notes = getContext<CaseNotesContext>(CASE_NOTES_CTX);
	const caseAccess = getContext<CaseAccessContext>(CASE_ACCESS_CTX);
	const note = $derived(notes.byId[noteId]);
	// Mirrors of war-room notes are read-only regardless of case access:
	// flagged on the note itself, or (for tree payloads lacking the
	// mirror columns) by living inside a locked mirror folder.
	const lockedFolder = $derived.by(() => {
		const dirId = note?.directory_id;
		if (dirId == null || !collectLockedFolderIds(notes.list.tree).has(dirId)) return null;
		return notes.foldersById[dirId] ?? null;
	});
	const mirrored = $derived(isMirroredNote(note) || lockedFolder !== null);
	const canWriteCase = $derived(caseAccess.canEdit());
	const canEdit = $derived(canWriteCase && !mirrored);

	const mirrorWarRoomId = $derived(
		note?.mirror?.war_room_id ??
			note?.mirror_war_room_id ??
			lockedFolder?.mirror_war_room_id ??
			null
	);
	const mirrorWarRoomName = $derived(
		note?.mirror?.war_room_name ||
			lockedFolder?.name.replace(/^War room · /, '') ||
			(mirrorWarRoomId != null ? `War room #${mirrorWarRoomId}` : 'unknown')
	);
	const mirrorUrl = $derived(
		mirrorSourceUrl({
			mirror: note?.mirror ?? null,
			mirror_source_note_id: note?.mirror_source_note_id ?? null,
			mirror_war_room_id: mirrorWarRoomId
		})
	);

	let copying = $state(false);

	// Fork the mirror into a normal, editable note via the regular
	// create-note API. Never targets a locked folder (the backend would
	// refuse); creates a "Local copies" folder when nothing else exists.
	const makeLocalCopy = async () => {
		if (!note || copying || !canWriteCase) return;
		copying = true;
		try {
			let directoryId = firstUnlockedFolder(notes.list.tree)?.id;
			if (directoryId == null) {
				const folder = await notes.createFolder({ name: 'Local copies' });
				directoryId = folder?.id;
			}
			if (directoryId == null) {
				toast({ title: irisT("Could not create a local copy", $irisLocale), variant: 'destructive' });
				return;
			}
			const copy = await notes.createNote({
				note_title: localCopyTitle(note.note_title),
				note_content: baseContent || note.note_content || '',
				directory_id: directoryId
			});
			if (!copy) {
				toast({
					title: irisT("Could not create a local copy", $irisLocale),
					description: notes.mutation.error ?? undefined,
					variant: 'destructive'
				});
				return;
			}
			toast({ title: irisT("Local copy created", $irisLocale), variant: 'success' });
			await goto(`/case/${caseId}/notes/${copy.note_id}`);
		} finally {
			copying = false;
		}
	};

	// The saved content, as the server has it
	let baseContent = $state('');
	// The editor's content once it has reported any. Kept apart from the
	// baseline, which the note load sets when it lands: the collaborative
	// editor ignores `value`, so overwriting this would report unsaved
	// edits as saved.
	let editorContent = $state<string | null>(null);
	const draftContent = $derived(editorContent ?? baseContent);
	let saving = $state(false);
	let lastError = $state<string | null>(null);
	let savedAt = $state(0);
	let typingUser = $state<string | null>(null);
	let typingTimeout: ReturnType<typeof setTimeout> | null = null;

	let dirty = $derived(draftContent !== baseContent);
	// `dirty` also flips on a peer's edits: only ours warrant a prompt
	let editedHere = $state(false);
	let unsynced = $state(false);

	const leaveReason = $derived(
		note && canEdit ? editorLeaveReason({ unsynced, unsaved: editedHere && dirty }) : null
	);
	guardLeave(() => leaveReason);
	$effect(() => onLeaveReasonChange?.(leaveReason));

	// Track which note we've initialized content for, so switching notes
	// resets the draft/base without clobbering in-progress edits on the same note.
	let loadedForNoteId = $state<number | undefined>(undefined);

	$effect(() => {
		const id = noteId;
		if (!Number.isFinite(id)) return;
		if (id === loadedForNoteId) return;

		loadedForNoteId = id;
		baseContent = '';
		editorContent = null;
		editedHere = false;
		unsynced = false;
		lastError = null;
		typingUser = null;

		notes.getNote(id).then((fresh) => {
			if (loadedForNoteId !== id) return;
			if (!fresh) return;

			baseContent = fresh.note_content ?? '';
		});
	});

	const saveNote = async () => {
		if (!note || !canEdit) return;

		const content = draftContent;
		saving = true;
		lastError = null;

		try {
			const result = await notes.patchNote(note.note_id, {
				note_title: note.note_title,
				note_content: content
			});

			if (result) {
				baseContent = content;
				// Edits made while saving are not part of this save
				if (editorContent === content) {
					editorContent = null;
					editedHere = false;
				}
				savedAt = Date.now();
			} else {
				lastError = 'Failed to save note';
			}
		} catch (e) {
			lastError = e instanceof Error ? e.message : 'Failed to save note';
		} finally {
			saving = false;
		}
	};

	const handleRemoteSave = (content: string) => {
		editorContent = content;
		baseContent = content;
		if (note) note.note_content = content;
	};

	const handleRemoteChange = (user: string) => {
		typingUser = user;
		if (typingTimeout) clearTimeout(typingTimeout);
		typingTimeout = setTimeout(() => (typingUser = null), 2000);
	};

	const handleDelete = async () => {
		if (!note || mirrored) return;

		if (!(await notes.removeNote(note.note_id))) {
			toast({
				title: irisT("Failed to delete note", $irisLocale),
				description: notes.mutation.error ?? irisT("The note is still in this case.", $irisLocale),
				variant: 'destructive'
			});

			return;
		}

		toast({ title: irisT("Note deleted", $irisLocale), variant: 'success' });
		onAfterDelete?.();
	};

	const handleRestoredRevision = (fresh: { note_content?: string }) => {
		// The revisions dialog already pushed the new content into the
		// case-notes context, so `note.note_content` is reactive. The
		// editor pane reads from `draftContent` though, which isn't
		// reactive against the note — sync it explicitly so the
		// markdown body the user sees matches what was restored.
		const next = fresh.note_content ?? '';
		baseContent = next;
		editorContent = null;
		editedHere = false;
	};
</script>

<div class="flex h-full min-h-0 w-full flex-col bg-white dark:bg-black/80">
	{#if note}
		<div class="shrink-0 px-6 pt-4">
			<NoteHeader
				{note}
				{dirty}
				{saving}
				{lastError}
				{typingUser}
				{canEdit}
				onSaveNote={saveNote}
				onDeleteNote={handleDelete}
				onRestoreRevision={handleRestoredRevision}
			/>
			{#if mirrored}
				<NoteMirrorBanner
					warRoomName={mirrorWarRoomName}
					sourceUrl={mirrorUrl}
					canCopy={canWriteCase}
					{copying}
					onMakeCopy={makeLocalCopy}
				/>
			{/if}
		</div>

		<div class="note-content-scroll min-h-0 flex-1 overflow-y-auto px-6 pb-6 pt-4">
			{#key note.note_id}
				<MarkDownEditor
					value={draftContent}
					onChange={(v) => {
						editorContent = v;
						note.note_content = v;
					}}
					onSave={saveNote}
					{caseId}
					noteId={note.note_id}
					collabMode="note"
					{savedAt}
					onRemoteSave={handleRemoteSave}
					onRemoteChange={handleRemoteChange}
					onLocalEdit={() => (editedHere = true)}
					onSyncStateChange={(v) => (unsynced = v)}
					readOnly={!canEdit}
				/>

				<!--
				  Custom-attributes panel lives at the bottom of the note
				  scroll pane rather than in a tab — the note editor
				  itself is a single-pane markdown surface with no tab
				  chrome. Gated on the schema presence map so the whole
				  wrapper (border, spacing, everything) disappears when
				  no admin schema is configured for `note`.
				-->
				{#if hasCustomAttributes.note === true}
					<div class="mt-6">
						<CustomAttributesTabWrapper
							objectType="note"
							existing={(note.custom_attributes ?? null) as Record<
								string,
								Record<string, unknown>
							> | null}
							{canEdit}
							onSave={async (values) => {
								const updated = await notes.patchNote(note.note_id, {
									custom_attributes: values
								});
								if (!updated) throw new Error('Failed to update note');
							}}
						/>
					</div>
				{/if}
			{/key}
		</div>
	{/if}
</div>

<style>
	.note-content-scroll {
		scrollbar-width: thin;
		scrollbar-color: transparent transparent;
		transition: scrollbar-color 0.2s ease;
	}

	.note-content-scroll:hover {
		scrollbar-color: hsl(var(--muted-foreground) / 0.35) transparent;
	}

	.note-content-scroll::-webkit-scrollbar {
		width: 8px;
	}

	.note-content-scroll::-webkit-scrollbar-track {
		background: transparent;
	}

	.note-content-scroll::-webkit-scrollbar-thumb {
		background-color: transparent;
		border-radius: 999px;
		transition: background-color 0.2s ease;
	}

	.note-content-scroll:hover::-webkit-scrollbar-thumb {
		background-color: hsl(var(--muted-foreground) / 0.35);
	}

	.note-content-scroll::-webkit-scrollbar-thumb:hover {
		background-color: hsl(var(--muted-foreground) / 0.55);
	}
</style>
