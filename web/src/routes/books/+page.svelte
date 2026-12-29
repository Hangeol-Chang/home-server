<script>
	import { Folder, BookOpen, Waypoints, LayoutGrid } from '@lucide/svelte';
	import { onMount } from 'svelte';
	import { getGraph, getNote, saveNote, createReview, linkBook } from '$lib/api/library.js';
	import BookPicker from '$lib/components/books/BookPicker.svelte';
	import BookCard from '$lib/components/books/BookCard.svelte';
	import { groupByYear } from '$lib/components/books/shelf.js';
	import { pullRepository } from '$lib/api/notebook.js';
	import TuiEditor from '$lib/components/notebook/TuiEditor.svelte';
	import '$lib/styles/module.css';
	import '$lib/styles/module-common.css';

	const DRAG_THRESHOLD = 5;
	const ZOOM_MIN = 0.2;
	const ZOOM_MAX = 3;
	const GRID_CELL = 80; // 배경 점선 격자 한 칸 (zoom 1 기준 px)
	const VIEW_KEY = 'books-view';

	// force layout 파라미터 (d3-force 기본값 계열). 화면이 너무 빽빽/헐겁다면 여기만 조정
	const REPULSION = 900; // 노드끼리 밀어내는 힘 (1/d) — 제목+날짜 라벨이 겹치지 않을 만큼
	const LINK_DISTANCE = 90;
	const LINK_STRENGTH = 0.3;
	const GRAVITY = 0.06; // 원점으로 당기는 힘 — 떨어진 덩어리가 멀리 날아가지 않게
	const VELOCITY_DECAY = 0.6;
	const ALPHA_DECAY = 0.977;
	const ALPHA_MIN = 0.002;

	function nodeRadius(node) {
		if (node.cover) return 33;
		return node.type === 'folder' ? 17 : 11;
	}

	let loading = $state(true);
	let error = $state('');
	let nodes = $state([]);
	let edges = $state([]);
	let pos = $state.raw({}); // path -> {x, y} 노드 중심 (시뮬레이션이 매 프레임 새 객체로 교체)
	let zoom = $state(1);
	let panX = $state(0);
	let panY = $state(0);
	let canvasWrapperEl = $state();
	let view = $state(null); // 'graph' | 'grid', null = 저장된 값을 읽기 전 (SSR)
	let shelf = $derived(groupByYear(nodes));

	// 시뮬레이션/드래그/핀치/팬 상태 (반응성 불필요)
	let sim = null; // { list, byPath, links, alpha }
	let simFrame = null;
	let dragState = null;
	let pinchState = null;
	let panState = null;

	let panelNode = $state(null);
	let panelBody = $state(null); // null = 불러오는 중 (로드 전에 저장해 파일을 비우지 않도록)
	let panelSaving = $state(false);
	let panelOriginal = ''; // 불러온 원문 — 바뀌었을 때만 저장
	let picker = $state(null); // null | { target: 노드 | null }

	onMount(() => {
		centerView(); // 캔버스가 숨기 전에 재야 한다
		try {
			view = localStorage.getItem(VIEW_KEY) === 'grid' ? 'grid' : 'graph';
		} catch {
			view = 'graph'; // 저장소가 막힌 브라우저
		}
		(async () => {
			try {
				await pullRepository();
			} catch (e) {
				console.warn('git pull 실패, 로컬 상태로 계속 진행:', e);
			}
			try {
				await reloadGraph();
			} catch (e) {
				error = e.message;
			} finally {
				loading = false;
			}
		})();
		return () => cancelAnimationFrame(simFrame);
	});

	async function reloadGraph() {
		const graph = await getGraph();
		nodes = graph.nodes;
		edges = graph.edges;
		startSimulation();
	}

	function toggleView() {
		view = view === 'grid' ? 'graph' : 'grid';
		try {
			localStorage.setItem(VIEW_KEY, view);
		} catch {
			// 기억만 못 할 뿐 전환은 된다
		}
	}

	function nodeByPath(path) {
		return nodes.find((n) => n.path === path);
	}

	// ===== Force layout =====
	// 기존 노드는 현재 위치를 유지하고, 새 노드는 연결된 노드 근처(없으면 원점 주변 나선)에 놓은 뒤 시뮬레이션을 다시 돌린다
	function startSimulation() {
		const prev = sim?.byPath ?? new Map();
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- 시뮬레이션 내부용, 반응성 불필요
		const byPath = new Map();
		const list = nodes.map((n, i) => {
			const old = prev.get(n.path);
			const s = old
				? { ...old, fx: null, fy: null }
				: { path: n.path, x: 0, y: 0, vx: 0, vy: 0, fx: null, fy: null, placed: false, i };
			byPath.set(n.path, s);
			return s;
		});
		const links = edges
			.map((e) => ({
				s: byPath.get(e.source),
				t: byPath.get(e.target),
				dist: LINK_DISTANCE
			}))
			.filter((l) => l.s && l.t);

		// 트리 순서(부모가 먼저 나옴)대로 배치하므로 대부분 부모 옆에 자리 잡는다
		for (const s of list) {
			if (s.placed !== false) continue;
			const anchor = links.find(
				(l) => (l.t === s && l.s.placed !== false) || (l.s === s && l.t.placed !== false)
			);
			const base = anchor ? (anchor.t === s ? anchor.s : anchor.t) : { x: 0, y: 0 };
			const angle = s.i * 2.39996; // golden angle
			const r = anchor ? 30 : 12 * Math.sqrt(s.i + 1);
			s.x = base.x + r * Math.cos(angle);
			s.y = base.y + r * Math.sin(angle);
			delete s.placed;
		}

		sim = { list, byPath, links, alpha: prev.size ? 0.5 : 1 };
		runSimulation();
	}

	function runSimulation() {
		if (simFrame) return;
		const step = () => {
			tick();
			if (sim.alpha < ALPHA_MIN && !dragState) {
				simFrame = null;
				return;
			}
			simFrame = requestAnimationFrame(step);
		};
		simFrame = requestAnimationFrame(step);
	}

	// ponytail: O(n²) 반발력 — 수백 노드까진 충분, 그 이상이면 Barnes-Hut(quadtree) 근사로 교체
	function tick() {
		const { list, links } = sim;
		const a = sim.alpha;
		for (let i = 0; i < list.length; i++) {
			const p = list[i];
			for (let j = i + 1; j < list.length; j++) {
				const q = list[j];
				let dx = q.x - p.x;
				let dy = q.y - p.y;
				if (dx === 0 && dy === 0) dx = Math.random() - 0.5;
				const d2 = Math.max(dx * dx + dy * dy, 25);
				const f = (REPULSION * a) / d2;
				p.vx -= dx * f;
				p.vy -= dy * f;
				q.vx += dx * f;
				q.vy += dy * f;
			}
		}
		for (const { s, t, dist } of links) {
			const dx = t.x + t.vx - s.x - s.vx;
			const dy = t.y + t.vy - s.y - s.vy;
			const d = Math.hypot(dx, dy) || 1;
			const f = ((d - dist) / d) * LINK_STRENGTH * a * 0.5;
			s.vx += dx * f;
			s.vy += dy * f;
			t.vx -= dx * f;
			t.vy -= dy * f;
		}
		const next = {};
		for (const p of list) {
			p.vx -= p.x * GRAVITY * a;
			p.vy -= p.y * GRAVITY * a;
			if (p.fx != null) {
				p.x = p.fx;
				p.y = p.fy;
				p.vx = p.vy = 0;
			} else {
				p.vx *= VELOCITY_DECAY;
				p.vy *= VELOCITY_DECAY;
				p.x += p.vx;
				p.y += p.vy;
			}
			next[p.path] = { x: p.x, y: p.y };
		}
		pos = next;
		sim.alpha *= ALPHA_DECAY;
	}

	// ===== 좌표 변환 / 뷰 =====
	function toWorld(clientX, clientY) {
		const rect = canvasWrapperEl.getBoundingClientRect();
		return { x: (clientX - rect.left - panX) / zoom, y: (clientY - rect.top - panY) / zoom };
	}

	function centerView() {
		if (!canvasWrapperEl) return;
		panX = canvasWrapperEl.clientWidth / 2;
		panY = canvasWrapperEl.clientHeight / 2;
	}

	// (clientX, clientY) 아래 지점을 고정한 채로 줌
	function zoomAt(clientX, clientY, newZoom) {
		const w = toWorld(clientX, clientY);
		const rect = canvasWrapperEl.getBoundingClientRect();
		zoom = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, newZoom));
		panX = clientX - rect.left - w.x * zoom;
		panY = clientY - rect.top - w.y * zoom;
	}

	// ===== 노드 드래그 (Obsidian처럼 드래그 중엔 고정, 놓으면 다시 시뮬레이션에 맡긴다) =====
	function handlePointerDown(e, node) {
		if (e.button !== 0) return;
		e.preventDefault();
		e.stopPropagation(); // 배경 팬이 같이 시작되지 않게
		dragState = { path: node.path, startX: e.clientX, startY: e.clientY, moved: false };
		window.addEventListener('pointermove', handlePointerMove);
		window.addEventListener('pointerup', handlePointerUp);
	}

	function handlePointerMove(e) {
		if (!dragState) return;
		if (
			!dragState.moved &&
			Math.hypot(e.clientX - dragState.startX, e.clientY - dragState.startY) <= DRAG_THRESHOLD
		) {
			return;
		}
		dragState.moved = true;
		const s = sim?.byPath.get(dragState.path);
		if (!s) return;
		const w = toWorld(e.clientX, e.clientY);
		s.fx = w.x;
		s.fy = w.y;
		sim.alpha = Math.max(sim.alpha, 0.3);
		runSimulation();
	}

	function handlePointerUp() {
		window.removeEventListener('pointermove', handlePointerMove);
		window.removeEventListener('pointerup', handlePointerUp);
		const { moved, path } = dragState ?? {};
		dragState = null;
		const s = path && sim?.byPath.get(path);
		if (s) s.fx = s.fy = null;
		if (!moved && path) openEditPanel(nodeByPath(path));
	}

	// ===== 캔버스 팬/줌 =====
	function handleWheelZoom(e) {
		e.preventDefault();
		zoomAt(e.clientX, e.clientY, zoom * Math.exp(-e.deltaY * 0.001));
	}

	function touchDistance(touches) {
		const [a, b] = touches;
		return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
	}

	function touchMidpoint(touches) {
		const [a, b] = touches;
		return { x: (a.clientX + b.clientX) / 2, y: (a.clientY + b.clientY) / 2 };
	}

	function handleTouchStart(e) {
		if (e.touches.length === 2) {
			handleWrapperPointerUp(); // 한 손가락 팬 취소, 핀치로 전환
			const mid = touchMidpoint(e.touches);
			pinchState = { dist: touchDistance(e.touches), zoom, world: toWorld(mid.x, mid.y) };
		}
	}

	function handleTouchMove(e) {
		if (pinchState && e.touches.length === 2) {
			e.preventDefault();
			const mid = touchMidpoint(e.touches);
			const rect = canvasWrapperEl.getBoundingClientRect();
			zoom = Math.min(
				ZOOM_MAX,
				Math.max(ZOOM_MIN, (pinchState.zoom * touchDistance(e.touches)) / pinchState.dist)
			);
			panX = mid.x - rect.left - pinchState.world.x * zoom;
			panY = mid.y - rect.top - pinchState.world.y * zoom;
		}
	}

	function handleTouchEnd(e) {
		if (e.touches.length < 2) pinchState = null;
	}

	// 빈 배경 드래그(왼쪽/휠 버튼, 한 손가락 터치)로 캔버스 이동
	function handleWrapperPointerDown(e) {
		if (e.button !== 0 && e.button !== 1) return;
		if (pinchState) return;
		e.preventDefault();
		panState = { startX: e.clientX, startY: e.clientY, panX, panY };
		window.addEventListener('pointermove', handleWrapperPointerMove);
		window.addEventListener('pointerup', handleWrapperPointerUp);
	}

	function handleWrapperPointerMove(e) {
		if (!panState) return;
		panX = panState.panX + (e.clientX - panState.startX);
		panY = panState.panY + (e.clientY - panState.startY);
	}

	function handleWrapperPointerUp() {
		panState = null;
		window.removeEventListener('pointermove', handleWrapperPointerMove);
		window.removeEventListener('pointerup', handleWrapperPointerUp);
	}

	async function openEditPanel(node) {
		if (node?.type !== 'file') return;
		panelNode = node;
		panelBody = null;
		try {
			const { content } = await getNote(node.path);
			if (panelNode?.path === node.path) panelBody = panelOriginal = content;
		} catch (e) {
			error = e.message;
			closePanel();
		}
	}

	function closePanel() {
		panelNode = null;
	}

	async function handlePick(book, { folder, read_date }) {
		const target = picker.target;
		if (!target) {
			const { path } = await createReview({ ...book, folder, read_date });
			picker = null;
			await reloadGraph();
			await openEditPanel(nodeByPath(path));
			return;
		}
		// 편집 중인 내용을 먼저 저장해야 책 정보와 서로 덮어쓰지 않는다
		if (panelBody !== panelOriginal) {
			await saveNote({ path: target.path, content: panelBody });
			panelOriginal = panelBody;
		}
		await linkBook({ ...book, path: target.path });
		picker = null;
		await reloadGraph();
		await openEditPanel(nodeByPath(target.path));
	}

	// 에디터 바깥 클릭: 바뀐 내용이 있으면 저장하고 닫는다 (저장 실패 시에는 열린 채로 남는다)
	function handleBackdropClick() {
		if (panelSaving) return;
		if (panelBody === null || panelBody === panelOriginal) closePanel();
		else savePanel();
	}

	// capture 단계에서 가로채야 에디터의 Ctrl+S(취소선)보다 먼저 처리된다
	function handleSaveShortcut(e) {
		if (!panelNode || !(e.ctrlKey || e.metaKey) || e.code !== 'KeyS') return;
		e.preventDefault();
		e.stopPropagation();
		if (!panelSaving) savePanel({ keepOpen: true });
	}

	async function savePanel({ keepOpen = false } = {}) {
		if (!panelNode || panelBody === null) return;
		panelSaving = true;
		error = '';
		try {
			const content = panelBody;
			await saveNote({ path: panelNode.path, content });
			panelOriginal = content;
			await reloadGraph();
			if (!keepOpen) closePanel();
		} catch (e) {
			error = e.message;
		} finally {
			panelSaving = false;
		}
	}
</script>

<svelte:window onkeydowncapture={handleSaveShortcut} />

<svelte:head>
	<title>Library - Home Server</title>
</svelte:head>

<div class="books-page">
	<div class="page-header">
		<div>
			<h1>Library</h1>
		</div>
		<div class="toolbar-actions">
			<button
				class="view-switch"
				style:visibility={view ? null : 'hidden'}
				role="switch"
				aria-checked={view === 'grid'}
				aria-label="그리드 보기"
				onclick={toggleView}
			>
				<span class="view-thumb"></span>
				<Waypoints size={15} strokeWidth={1.75} />
				<LayoutGrid size={15} strokeWidth={1.75} />
			</button>
			<!-- 자리를 남겨야 뷰를 바꿀 때 스위치가 밀리지 않는다 -->
			<button
				class="btn-secondary"
				style:visibility={view === 'graph' ? null : 'hidden'}
				onclick={centerView}
			>
				가운데로
			</button>
			<button class="btn-primary" onclick={() => (picker = { target: null })} disabled={loading}>
				+ 새 독후감
			</button>
		</div>
	</div>

	{#if error}
		<div class="error-message">{error}</div>
	{/if}

	<div
		class="canvas-wrapper"
		role="presentation"
		hidden={view === 'grid'}
		style:visibility={view ? null : 'hidden'}
		bind:this={canvasWrapperEl}
		style:background-size="{GRID_CELL * zoom}px {GRID_CELL * zoom}px"
		style:background-position="{panX - (GRID_CELL * zoom) / 2}px {panY - (GRID_CELL * zoom) / 2}px"
		onwheel={handleWheelZoom}
		onpointerdown={handleWrapperPointerDown}
		ontouchstart={handleTouchStart}
		ontouchmove={handleTouchMove}
		ontouchend={handleTouchEnd}
	>
		{#if loading}
			<div class="spinner"></div>
		{/if}
		<div class="canvas-content" style="transform: translate({panX}px, {panY}px) scale({zoom});">
			<svg class="edges-layer">
				{#each edges as edge (edge.target)}
					{@const a = pos[edge.source]}
					{@const b = pos[edge.target]}
					{#if a && b}
						<line
							x1={a.x}
							y1={a.y}
							x2={b.x}
							y2={b.y}
							stroke="var(--border-color-dark)"
							stroke-width="1.5"
						/>
					{/if}
				{/each}
			</svg>

			{#each nodes as node (node.path)}
				{@const p = pos[node.path]}
				{#if p}
					<div
						class="book-node"
						class:folder-node={node.type === 'folder'}
						class:selected={panelNode?.path === node.path}
						style="left: {p.x}px; top: {p.y - nodeRadius(node)}px;"
						onpointerdown={(e) => handlePointerDown(e, node)}
						onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && openEditPanel(node)}
						role="button"
						tabindex="0"
					>
						{#if node.cover}
							<img class="node-cover" src={node.cover} alt="" draggable="false" />
						{:else}
							<div class="node-circle">
								{#if node.type === 'folder'}<Folder size={16} strokeWidth={1.75} />{:else}<BookOpen
										size={13}
										strokeWidth={1.75}
									/>{/if}
							</div>
						{/if}
						<span class="node-name" title={node.name}>{node.name}</span>
						{#if node.read_date}<span class="node-date">{node.read_date}</span>{/if}
					</div>
				{/if}
			{/each}
		</div>
	</div>

	{#if view === 'grid'}
		{#if loading}
			<div class="spinner"></div>
		{/if}
		{#each shelf as group (group.name)}
			<section>
				<h2 class="shelf-year">{group.name}</h2>
				<div class="shelf-grid">
					{#each group.books as book (book.path)}
						<BookCard {book} onclick={() => openEditPanel(book)} />
					{/each}
				</div>
			</section>
		{/each}
	{/if}
</div>

{#if panelNode}
	<div class="panel-backdrop" role="presentation" onclick={handleBackdropClick}></div>
	<div class="side-panel">
		<div class="side-panel-header">
			<h2>{panelNode.name}</h2>
			<button class="btn-secondary" onclick={closePanel} disabled={panelSaving}>닫기</button>
		</div>

		{#if error}
			<div class="error-message">{error}</div>
		{/if}

		<div class="side-panel-editor">
			{#if panelBody !== null}
				{#key panelNode.path}
					<TuiEditor bind:value={panelBody} height="100%" previewStyle="tab" />
				{/key}
			{/if}
		</div>

		<div class="side-panel-footer">
			<button
				class="btn-cancel"
				onclick={() => (picker = { target: panelNode })}
				disabled={panelSaving || panelBody === null}
			>
				책 지정
			</button>
			<button class="btn-submit" onclick={() => savePanel()} disabled={panelSaving || panelBody === null}>
				{panelSaving ? '저장 중...' : '저장'}
			</button>
		</div>
	</div>
{/if}

{#if picker}
	<BookPicker
		target={picker.target}
		folders={nodes.filter((n) => n.type === 'folder')}
		onPick={handlePick}
		onClose={() => (picker = null)}
	/>
{/if}

<style>
	.toolbar-actions,
	.side-panel-footer {
		gap: 8px;
	}

	.toolbar-actions {
		display: flex;
		align-items: center;
	}

	.view-switch {
		position: relative;
		display: grid;
		grid-template-columns: 28px 28px;
		place-items: center;
		height: 32px;
		padding: 2px;
		border: 1px solid var(--border-color-dark);
		border-radius: 16px;
		background: var(--bg-white);
		color: var(--text-tertiary);
		cursor: pointer;
	}

	.view-thumb {
		position: absolute;
		top: 2px;
		left: 2px;
		width: 26px;
		height: 26px;
		margin-left: 1px;
		border-radius: 50%;
		background: var(--accent);
		transition: transform 0.15s;
	}

	.view-switch[aria-checked='true'] .view-thumb {
		transform: translateX(28px);
	}

	/* 아이콘은 thumb 위에 그리고, 켜진 쪽만 진하게 */
	.view-switch :global(svg) {
		position: relative;
	}

	.view-switch[aria-checked='false'] :global(svg:first-of-type),
	.view-switch[aria-checked='true'] :global(svg:last-of-type) {
		color: var(--text-primary);
	}

	.shelf-year {
		margin: 0 0 12px;
		font-size: 1.1rem;
		color: var(--text-primary);
	}

	.shelf-grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(110px, 1fr));
		align-items: start;
		gap: 20px 16px;
		margin-bottom: 16px;
	}

	.node-cover {
		width: 46px;
		height: 66px;
		object-fit: cover;
		border-radius: 3px;
		box-shadow: var(--shadow-md);
	}

	.book-node.selected .node-cover {
		outline: 2px solid var(--accent);
		outline-offset: 2px;
	}

	.books-page {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}

	.canvas-wrapper {
		position: relative;
		width: 100%;
		height: calc(100vh - 200px);
		min-height: 480px;
		overflow: hidden;
		background: var(--bg-white);
		/* 선을 타일 가운데에 둬야 가장자리에서 잘리지 않는다. 선 굵기는 zoom과 무관하게 1px */
		background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'%3E%3Cpath d='M0 20H40M20 0V40' stroke='%23e8e8e8' stroke-dasharray='4' vector-effect='non-scaling-stroke'/%3E%3C/svg%3E");
		touch-action: none;
		cursor: move;
	}

	.canvas-wrapper .spinner {
		position: absolute;
		inset: 0;
		margin: auto;
	}

	/* 원점(0,0)이 시뮬레이션 중심, pan/zoom은 transform으로 */
	.canvas-content {
		position: absolute;
		top: 0;
		left: 0;
		width: 0;
		height: 0;
		transform-origin: 0 0;
	}

	.edges-layer {
		position: absolute;
		top: 0;
		left: 0;
		width: 1px;
		height: 1px;
		overflow: visible;
		pointer-events: none;
	}

	.book-node {
		position: absolute;
		width: max-content;
		max-width: 160px;
		transform: translateX(-50%);
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 2px;
		cursor: grab;
		user-select: none;
		touch-action: none;
	}

	.book-node:active {
		cursor: grabbing;
	}

	.node-circle {
		width: 22px;
		height: 22px;
		flex-shrink: 0;
		border-radius: 50%;
		display: flex;
		align-items: center;
		justify-content: center;
		font-size: 11px;
		background: var(--bg-secondary);
		color: var(--text-primary);
		box-shadow: var(--shadow-sm);
		transition:
			box-shadow 0.15s,
			transform 0.1s;
	}

	.book-node.folder-node .node-circle {
		width: 34px;
		height: 34px;
		font-size: 15px;
		border: 2px solid var(--bg-white);
		outline: 2px solid var(--border-color-dark);
	}

	.book-node:not(.folder-node) .node-circle {
		border: 1px solid var(--border-color-dark);
	}

	.book-node:hover .node-circle {
		transform: translateY(-2px);
		box-shadow: var(--shadow-md);
	}

	.book-node.selected .node-circle {
		outline: 2px solid var(--accent);
		outline-offset: 2px;
	}

	.node-name {
		font-size: 0.7rem;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		max-width: 130px;
		color: var(--text-primary);
	}

	.node-date {
		font-size: 0.6rem;
		color: var(--text-tertiary);
	}

	.panel-backdrop {
		position: fixed;
		inset: 0;
		z-index: 1001; /* 헤더(1000)까지 덮는다 */
		background: rgba(0, 0, 0, 0.3);
		backdrop-filter: blur(4px);
	}

	.side-panel {
		position: fixed;
		top: 0;
		right: 0;
		bottom: 0;
		width: min(600px, 90vw);
		background: var(--bg-primary);
		box-shadow: var(--shadow-lg);
		z-index: 1002;
		display: flex;
		flex-direction: column;
		padding: 10px 12px;
		gap: 8px;
	}

	.side-panel-header {
		display: flex;
		justify-content: space-between;
		align-items: center;
	}

	.side-panel-editor {
		flex: 1;
		min-height: 0;
	}

	.side-panel-footer {
		display: flex;
		justify-content: flex-end;
	}
</style>
