<script>
	import { Folder } from '@lucide/svelte';
	import { listFbFiles, moveFb } from '$lib/api/filebrowser.js';

	// items: 경로 배열, action: 'move' | 'copy'
	let { items, action, start = '/', onclose, ondone } = $props();

	let cwd = $state(start);
	let folders = $state([]);
	let busy = $state(false);
	let error = $state('');

	async function load(path) {
		error = '';
		try {
			const res = await listFbFiles(path);
			cwd = path;
			folders = res.items.filter((i) => i.isFolder && !items.includes(i.id));
		} catch (e) {
			error = e.message;
		}
	}
	load(start);

	const up = () => load(cwd.replace(/\/[^/]+\/?$/, '') || '/');

	async function submit() {
		busy = true;
		error = '';
		try {
			await moveFb(items, cwd, action);
			ondone?.();
		} catch (e) {
			error = e.message;
		} finally {
			busy = false;
		}
	}
</script>

<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_static_element_interactions -->
<div role="none" class="overlay" onclick={onclose}>
	<div role="none" class="dialog" onclick={(e) => e.stopPropagation()}>
		<h3>{items.length}개 항목 {action === 'copy' ? '복사' : '이동'}</h3>
		<div class="path">{cwd}</div>
		<ul>
			{#if cwd !== '/'}<li><button onclick={up}>.. 상위 폴더</button></li>{/if}
			{#each folders as f (f.id)}
				<li><button onclick={() => load(f.id)}><Folder size={16} strokeWidth={1.75} /> {f.name}</button></li>
			{:else}
				<li class="empty">하위 폴더 없음</li>
			{/each}
		</ul>
		{#if error}<div class="err">{error}</div>{/if}
		<div class="foot">
			<button class="btn-cancel" onclick={onclose}>취소</button>
			<button class="btn-submit" onclick={submit} disabled={busy}>{busy ? '처리 중...' : `여기로 ${action === 'copy' ? '복사' : '이동'}`}</button>
		</div>
	</div>
</div>

<style>
	.overlay { position: fixed; inset: 0; background: color-mix(in srgb, var(--color-main-1), transparent 40%); display: flex; align-items: center; justify-content: center; z-index: 1100; }
	.dialog { background: var(--bg-white); border-radius: var(--radius-md); width: min(92vw, 420px); padding: 18px; box-shadow: var(--shadow-lg); display: flex; flex-direction: column; gap: 10px; }
	h3 { margin: 0; font-size: 1rem; }
	.path { font-size: 0.8rem; color: var(--text-tertiary); word-break: break-all; }
	ul { list-style: none; margin: 0; padding: 0; max-height: 40vh; overflow: auto; border: 1px solid var(--border-color); border-radius: var(--radius-sm); }
	li button { display: flex; align-items: center; gap: 8px; width: 100%; background: none; border: none; padding: 8px 10px; text-align: left; cursor: pointer; color: var(--text-primary); }
	li button:hover { background: var(--bg-tertiary); }
	.empty { padding: 10px; color: var(--text-tertiary); font-size: 0.85rem; }
	.err { color: var(--text-danger); font-size: 0.85rem; }
	.foot { display: flex; justify-content: flex-end; gap: 8px; }
</style>
