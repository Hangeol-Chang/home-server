<script>
	// 책 검색 → 선택. target이 없으면 새 독후감, 있으면 그 글에 책을 지정한다.
	import { searchBooks } from '$lib/api/library.js';
	import { tabNav } from '$lib/tabNav.js';
	import { device } from '$lib/stores/device';
	import '$lib/styles/module.css';

	let { target = null, folders = [], onPick, onClose } = $props();

	const now = new Date();
	const thisMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;

	// svelte-ignore state_referenced_locally -- 열릴 때의 값만 초기값으로 쓴다
	let query = $state(target?.name ?? '');
	// svelte-ignore state_referenced_locally
	let folder = $state(
		folders.find((f) => f.name === String(now.getFullYear()))?.path ?? folders[0]?.path
	);
	// svelte-ignore state_referenced_locally
	let cover = $state(target?.cover ?? '');
	let readDate = $state(thisMonth);
	let books = $state(null);
	let busy = $state(false);
	let error = $state('');

	async function run(action) {
		busy = true;
		error = '';
		try {
			await action();
		} catch (e) {
			error = e.message;
		} finally {
			busy = false;
		}
	}

	function search(e) {
		e.preventDefault();
		if (!query.trim()) return;
		run(async () => {
			books = null;
			books = await searchBooks(query.trim());
		});
	}

	function pick(book) {
		run(() => onPick(book, { folder, read_date: readDate }));
	}
</script>

<div
	class="modal-overlay picker-overlay"
	role="presentation"
	onclick={(e) => e.target === e.currentTarget && onClose()}
>
	<div
		class="modal-container picker"
		class:mobile={$device.isMobile}
		class:tablet={$device.isTablet}
		role="dialog"
		aria-modal="true"
		aria-label="책 검색"
	>
		<form use:tabNav onsubmit={search}>
			<div class="chart-header">
				<h3>{target ? '책 지정' : '새 독후감'}</h3>
				<button type="button" class="icon-btn" onclick={onClose} aria-label="닫기">
					<svg
						width="20"
						height="20"
						viewBox="0 0 24 24"
						fill="none"
						stroke="currentColor"
						stroke-width="2"
					>
						<line x1="18" y1="6" x2="6" y2="18"></line>
						<line x1="6" y1="6" x2="18" y2="18"></line>
					</svg>
				</button>
			</div>

			{#if error}
				<div class="error-message">{error}</div>
			{/if}

			{#if !target}
				<div class="form-group">
					<label for="book-folder">폴더</label>
					<select id="book-folder" bind:value={folder}>
						{#each folders as f (f.path)}
							<option value={f.path}>{f.path}</option>
						{/each}
					</select>
				</div>
				<div class="form-group">
					<label for="book-read-date">읽은 달 <span class="required">*</span></label>
					<input
						id="book-read-date"
						type="month"
						bind:value={readDate}
						required
						onclick={(e) => e.currentTarget.showPicker?.()}
					/>
				</div>
			{/if}

			<div class="form-group">
				<label for="book-query">책 검색</label>
				<input id="book-query" type="search" placeholder="책 제목, 저자" bind:value={query} />
				<button class="btn-submit" type="submit" disabled={busy}>검색</button>
			</div>
		</form>

		<ul class="results">
			{#each books ?? [] as book, i (i)}
				<li>
					<button type="button" disabled={busy} onclick={() => pick(book)}>
						{#if book.cover}<img src={book.cover} alt="" />{:else}<span class="no-cover"
								>표지 없음</span
							>{/if}
						<span><strong>{book.title}</strong><br />{book.author}</span>
					</button>
				</li>
			{:else}
				{#if books}<li>검색 결과 없음</li>{/if}
			{/each}
		</ul>

		{#if target}
			<div class="form-group">
				<label for="book-cover">표지 주소</label>
				<input id="book-cover" type="url" placeholder="이미지 주소 직접 입력" bind:value={cover} />
				<button
					type="button"
					class="btn-submit"
					disabled={busy || !cover.trim()}
					onclick={() => pick({ cover })}
				>
					적용
				</button>
			</div>
		{/if}

		<div class="form-actions">
			<button type="button" class="btn-cancel" onclick={onClose}>취소</button>
			{#if !target}
				<button
					type="button"
					class="btn-submit"
					disabled={busy || !query.trim()}
					onclick={() => pick({ title: query })}
				>
					검색 없이 제목만으로 작성
				</button>
			{/if}
		</div>
	</div>
</div>

<style>
	/* 편집 패널(1002) 위에 뜬다 */
	.picker-overlay {
		z-index: 1003;
	}

	.picker {
		display: flex;
		flex-direction: column;
		max-width: 560px;
	}

	/* 결과 목록만 스크롤 */
	.results {
		list-style: none;
		margin: 0;
		padding: 0;
		overflow-y: auto;
		min-height: 80px;
		flex: 1 1 auto;
	}

	.results button {
		display: flex;
		gap: 10px;
		align-items: center;
		width: 100%;
		padding: 6px;
		background: none;
		border: none;
		border-bottom: 1px solid var(--border-color);
		text-align: left;
		color: var(--text-primary);
		cursor: pointer;
	}

	.results img,
	.no-cover {
		width: 44px;
		height: 64px;
		flex-shrink: 0;
		object-fit: cover;
	}

	.no-cover {
		font-size: 0.6rem;
		color: var(--text-tertiary);
	}
</style>
