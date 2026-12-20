<script>
	import { X, Save } from '@lucide/svelte';
	import { readFbText, writeFbText } from '$lib/api/filebrowser.js';

	let { file, onclose } = $props();

	let text = $state('');
	let saved = $state('');
	let loading = $state(true);
	let busy = $state(false);
	let error = $state('');
	const dirty = $derived(text !== saved);

	readFbText(file.id)
		.then((r) => (text = saved = r.content ?? ''))
		.catch((e) => (error = e.message))
		.finally(() => (loading = false));

	async function save() {
		if (busy || loading) return;
		busy = true;
		error = '';
		try {
			await writeFbText(file.id, text);
			saved = text;
		} catch (e) {
			error = e.message;
		} finally {
			busy = false;
		}
	}

	function close() {
		if (dirty && !confirm('저장하지 않은 변경사항이 있습니다. 닫을까요?')) return;
		onclose?.();
	}

	function onkey(e) {
		if ((e.ctrlKey || e.metaKey) && e.key === 's') {
			e.preventDefault();
			save();
		}
	}
</script>

<svelte:window onkeydown={onkey} />

<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_static_element_interactions -->
<div role="none" class="overlay" onclick={close}>
	<div role="none" class="editor" onclick={(e) => e.stopPropagation()}>
		<div class="head">
			<span class="title">{file.name}{dirty ? ' *' : ''}</span>
			<button class="btn-submit" onclick={save} disabled={!dirty || busy} aria-label="저장"><Save size={16} strokeWidth={1.75} /> 저장</button>
			<button class="icon-btn" onclick={close} aria-label="닫기"><X size={16} strokeWidth={1.75} /></button>
		</div>
		{#if error}<div class="err">{error}</div>{/if}
		<textarea bind:value={text} disabled={loading} spellcheck="false"></textarea>
	</div>
</div>

<style>
	.overlay { position: fixed; inset: 0; background: color-mix(in srgb, var(--color-main-1), transparent 40%); display: flex; align-items: center; justify-content: center; z-index: 1100; }
	.editor { background: var(--bg-white); border-radius: var(--radius-md); width: 90vw; max-width: 1000px; height: 85vh; display: flex; flex-direction: column; overflow: hidden; box-shadow: var(--shadow-lg); }
	.head { display: flex; align-items: center; gap: 8px; padding: 12px 16px; border-bottom: 1px solid var(--border-color); }
	.title { flex: 1; font-weight: 600; font-size: 0.95rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.head :global(.btn-submit) { display: inline-flex; align-items: center; gap: 4px; padding: 6px 14px; }
	.head :global(.btn-submit:disabled) { opacity: 0.5; cursor: default; }
	.err { color: var(--text-danger); padding: 8px 16px; font-size: 0.85rem; }
	textarea { flex: 1; border: none; outline: none; resize: none; padding: 14px 16px; font-family: ui-monospace, monospace; font-size: 0.85rem; line-height: 1.5; background: var(--bg-white); color: var(--text-primary); tab-size: 4; }
</style>
