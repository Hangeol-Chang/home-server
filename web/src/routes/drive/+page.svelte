<script>
	import { Folder, FileText, Image, Film, Music, FileArchive, Paperclip, Download, X, Upload, FolderPlus, Trash2, Pencil, FolderInput, Copy, LayoutGrid, List, FolderUp, FilePen, PackageOpen } from '@lucide/svelte';
	import { moveFb, listFbFiles, getFbContentUrl, uploadFbFile, mkdirFb, deleteFb, renameFb, searchFb, getFbZipUrl, getFbThumbUrl } from '$lib/api/filebrowser.js';
	import FbMoveDialog from '$lib/components/drive/FbMoveDialog.svelte';
	import FbTextEditor from '$lib/components/drive/FbTextEditor.svelte';
	import { onMount } from 'svelte';
	import { device } from '$lib/stores/device';
	import '$lib/styles/module.css';
	import '$lib/styles/module-common.css';

	let uploads = $state([]); // { name, progress, error }
	let fileInput = $state(null);
	const contentUrl = (file, download = false) => getFbContentUrl(file.id, download);

	let items = $state([]);
	let breadcrumb = $state([{ id: null, name: '홈' }]);
	let currentFolderId = $state(null);
	let loading = $state(false);
	let error = $state('');

	// File Browser 전용 상태
	let selected = $state([]); // item.id 배열
	let sortKey = $state('name-asc'); // name-asc | name-desc | date-asc | date-desc
	let groupBy = $state('none'); // none | type | date | name
	let view = $state('list'); // list | grid
	let query = $state('');
	let searchMode = $state(false);
	let moveDlg = $state(null); // { items, action }
	let editorFile = $state(null);
	let dragOver = $state(false);
	let folderInput = $state(null);
	let searchTimer;

	const TEXT_EXT = /\.(txt|md|json|ya?ml|toml|ini|cfg|conf|env|log|csv|tsv|xml|html?|css|scss|js|mjs|ts|jsx|tsx|svelte|vue|py|sh|bash|sql|java|c|h|cpp|hpp|go|rs|rb|php|lua|gitignore|dockerfile)$/i;
	const isEditable = (f) => !f.isFolder && (f.mimeType?.startsWith('text/') || TEXT_EXT.test(f.name)) && Number(f.size ?? 0) < 2 * 1024 * 1024;
	const hasThumb = (f) => f.hasPreview && (f.mimeType?.startsWith('image/') || f.mimeType?.startsWith('video/'));

	/** 확장자는 항상 보이게: 이름 본문만 말줄임 */
	function splitExt(f) {
		const i = f.name.lastIndexOf('.');
		return f.isFolder || i <= 0 ? { base: f.name, ext: '' } : { base: f.name.slice(0, i), ext: f.name.slice(i) };
	}
	const takenOf = (i) => i.takenAt ?? i.modifiedTime ?? '';
	const SORTS = [
		{ value: 'name-asc', label: '이름 ↑' },
		{ value: 'name-desc', label: '이름 ↓' },
		{ value: 'date-asc', label: '날짜 ↑ (오래된 순)' },
		{ value: 'date-desc', label: '날짜 ↓ (최신 순)' }
	];
	const GROUPS = [
		{ value: 'none', label: '분류 없음' },
		{ value: 'type', label: '종류' },
		{ value: 'date', label: '날짜' },
		{ value: 'name', label: '이름' }
	];

	function typeGroup(i) {
		if (i.isFolder) return [0, '폴더'];
		const m = i.mimeType ?? '';
		if (m.startsWith('video/')) return [1, '동영상'];
		if (m.startsWith('image/')) return [2, '이미지'];
		if (m.startsWith('audio/')) return [3, '오디오'];
		if (m === 'application/pdf' || m.startsWith('text/') || /\.(docx?|xlsx?|pptx?|hwp|md|txt)$/i.test(i.name)) return [4, '문서'];
		if (/\.(zip|rar|7z|tar|gz)$/i.test(i.name)) return [5, '압축 파일'];
		return [6, '기타'];
	}
	function dateGroup(i) {
		if (i.isFolder) return ['0', '폴더'];
		const d = takenOf(i);
		return d ? [d.slice(0, 7), `${d.slice(0, 4)}년 ${Number(d.slice(5, 7))}월`] : ['0000', '날짜 없음'];
	}
	function nameGroup(i) {
		if (i.isFolder) return ['0', '폴더'];
		const c = i.name[0].toUpperCase();
		if (c >= '가' && c <= '힣') {
			const label = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'[Math.floor((c.charCodeAt(0) - 0xac00) / 588)];
			return ['2' + label, label];
		}
		if (/[A-Z]/.test(c)) return ['3' + c, c];
		if (/[0-9]/.test(c)) return ['1숫자', '숫자'];
		return ['9', '기타'];
	}

	/** 정렬 + 분류 → [{ key, label, items }] (분류 없음이면 라벨 없는 섹션 1개) */
	const sections = $derived.by(() => {
		const [by, ord] = sortKey.split('-');
		const dir = ord === 'asc' ? 1 : -1;
		const cmp = (a, b) => {
			if (a.isFolder !== b.isFolder) return a.isFolder ? -1 : 1;
			const x = by === 'date' ? takenOf(a) : a.name.toLowerCase();
			const y = by === 'date' ? takenOf(b) : b.name.toLowerCase();
			return (x < y ? -1 : x > y ? 1 : x === y ? a.name.localeCompare(b.name) : 0) * dir;
		};
		const sorted = [...items].sort(cmp);
		if (groupBy === 'none') return [{ key: '', label: '', items: sorted }];
		const fn = groupBy === 'type' ? typeGroup : groupBy === 'date' ? dateGroup : nameGroup;
		const map = new Map();
		for (const it of sorted) {
			const [k, label] = fn(it);
			if (!map.has(k)) map.set(k, { key: k, label, items: [] });
			map.get(k).items.push(it);
		}
		const out = [...map.values()];
		// 폴더 섹션은 항상 맨 위, 나머지는 종류=고정 순서 / 날짜·이름=정렬 방향
		const folder = out.filter((g) => g.label === '폴더');
		const rest = out.filter((g) => g.label !== '폴더');
		if (groupBy !== 'type') rest.sort((a, b) => (a.key < b.key ? -1 : 1) * (groupBy === 'date' ? (by === 'date' ? dir : -1) : dir));
		return [...folder, ...rest];
	});
	const selItems = $derived(items.filter((i) => selected.includes(i.id)));
	const allSelected = $derived(items.length > 0 && selected.length === items.length);

	const flat = $derived(sections.flatMap((g) => g.items));
	const parentId = $derived(breadcrumb.length > 1 ? (breadcrumb[breadcrumb.length - 2].id ?? '/') : null);
	let anchorId = null;
	let dragIds = $state([]);
	let dropTarget = $state(null);
	let listEl = $state(null);
	let band = $state(null); // { x1, y1, x2, y2 } (client 좌표)

	function toggleSel(id) {
		selected = selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id];
		anchorId = id;
	}

	function open(item) {
		if (!searchMode && !item.isFolder && !isPreviewable(item.mimeType)) return;
		openResult(item);
	}

	/** 데스크톱: 클릭=선택(Ctrl 토글, Shift 범위), 더블클릭=열기. 모바일: 탭=열기 */
	function onItemClick(e, item) {
		if (e.target.closest('input, a, .icon-btn')) return;
		if ($device.isMobile) return open(item);
		if (e.shiftKey && anchorId) {
			const ids = flat.map((i) => i.id);
			const a = ids.indexOf(anchorId), b = ids.indexOf(item.id);
			if (a >= 0 && b >= 0) {
				const range = ids.slice(Math.min(a, b), Math.max(a, b) + 1);
				selected = e.ctrlKey || e.metaKey ? [...new Set([...selected, ...range])] : range;
				return;
			}
		}
		if (e.ctrlKey || e.metaKey) return toggleSel(item.id);
		selected = [item.id];
		anchorId = item.id;
	}

	const goUp = () => navigateTo(breadcrumb.length - 2);

	// ---- 드래그 앤 드롭으로 이동 (Ctrl 누르고 놓으면 복사) ----
	const canDrop = (target) => dragIds.length > 0 && !dragIds.some((id) => id === target || target.startsWith(id + '/'));

	function dropProps(target) {
		return {
			ondragover: (e) => {
				if (!canDrop(target)) return;
				e.preventDefault();
				e.stopPropagation();
				e.dataTransfer.dropEffect = e.ctrlKey ? 'copy' : 'move';
				dropTarget = target;
			},
			ondragleave: (e) => {
				if (!e.currentTarget.contains(e.relatedTarget) && dropTarget === target) dropTarget = null;
			},
			ondrop: async (e) => {
				if (!canDrop(target)) return;
				e.preventDefault();
				e.stopPropagation();
				const ids = [...dragIds];
				const action = e.ctrlKey || e.metaKey ? 'copy' : 'move';
				dragEnd();
				try {
					await moveFb(ids, target, action);
					await loadFolder(currentFolderId);
				} catch (err) {
					error = err.message;
				}
			}
		};
	}

	function dragEnd() {
		dragIds = [];
		dropTarget = null;
	}

	function itemProps(item) {
		return {
			'data-id': item.id,
			draggable: !$device.isMobile,
			onclick: (e) => onItemClick(e, item),
			ondblclick: (e) => !$device.isMobile && !e.target.closest('input, a, .icon-btn') && open(item),
			ondragstart: (e) => {
				if (!selected.includes(item.id)) selected = [item.id];
				dragIds = [...selected];
				e.dataTransfer.setData('text/plain', dragIds.join('\n'));
				e.dataTransfer.effectAllowed = 'copyMove';
			},
			ondragend: dragEnd,
			...(item.isFolder ? dropProps(item.id) : {})
		};
	}

	// ---- 빈 곳에서 마우스 드래그로 범위 선택 ----
	function onBandStart(e) {
		if (e.button !== 0 || $device.isMobile || e.target.closest('[data-id], input, button, a, select, th')) return;
		e.preventDefault();
		const base = e.ctrlKey || e.metaKey ? [...selected] : [];
		selected = base;
		band = { x1: e.clientX, y1: e.clientY, x2: e.clientX, y2: e.clientY };
		const move = (ev) => {
			band = { ...band, x2: ev.clientX, y2: ev.clientY };
			const l = Math.min(band.x1, band.x2), r = Math.max(band.x1, band.x2);
			const t = Math.min(band.y1, band.y2), b = Math.max(band.y1, band.y2);
			const hit = [...listEl.querySelectorAll('[data-id]')]
				.filter((el) => {
					const k = el.getBoundingClientRect();
					return k.left < r && k.right > l && k.top < b && k.bottom > t;
				})
				.map((el) => el.dataset.id)
				.filter((id) => id !== '..');
			selected = [...new Set([...base, ...hit])];
		};
		const up = () => {
			band = null;
			window.removeEventListener('mousemove', move);
			window.removeEventListener('mouseup', up);
		};
		window.addEventListener('mousemove', move);
		window.addEventListener('mouseup', up);
	}

	function onKey(e) {
		if (e.target.closest?.('input, textarea, select')) return;
		if (e.key === 'Escape') selected = [];
		else if ((e.ctrlKey || e.metaKey) && e.key === 'a') {
			e.preventDefault();
			selected = items.map((i) => i.id);
		}
	}
	const toggleAll = () => (selected = allSelected ? [] : items.map((i) => i.id));

	// 미리보기 상태
	let previewFile = $state(null); // { id, name, mimeType }
	let previewUrl = $state('');
	let previewAspectRatio = $state(16 / 9);
	let videoEl = $state(null);
	let bufferedRanges = $state([]);
	let bufferedPercent = $state(0);
	let playedPercent = $state(0);
	let downloadSpeedText = $state('-');
	let bufferedText = $state('0% 로드');
	let lastBufferSample = $state(null); // { t, bytes }

	const ICON_MAP = {
		folder: Folder,
		'application/pdf': FileText,
		'image/jpeg': Image,
		'image/png': Image,
		'image/gif': Image,
		'image/webp': Image,
		'video/mp4': Film,
		'video/quicktime': Film,
		'audio/mpeg': Music,
		'audio/wav': Music,
		'text/plain': FileText,
		'application/zip': FileArchive,
	};

	function getIcon(mimeType) {
		return ICON_MAP[mimeType] ?? Paperclip;
	}

	function formatSize(bytes) {
		if (!bytes) return '-';
		const n = parseInt(bytes);
		if (n < 1024) return `${n} B`;
		if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
		if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
		return `${(n / 1024 ** 3).toFixed(1)} GB`;
	}

	function formatDate(iso) {
		if (!iso) return '-';
		return new Date(iso).toLocaleDateString('ko-KR', {
			year: 'numeric', month: '2-digit', day: '2-digit'
		});
	}

	function formatBytes(bytes) {
		if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
		if (bytes < 1024) return `${bytes.toFixed(0)} B`;
		if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
		if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(2)} MB`;
		return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
	}

	function getFileSizeBytes(file) {
		const n = Number.parseInt(file?.size ?? '', 10);
		return Number.isFinite(n) ? Math.max(0, n) : 0;
	}

	function getMergedBufferedRanges(video) {
		const ranges = [];
		for (let i = 0; i < video.buffered.length; i++) {
			ranges.push({ start: video.buffered.start(i), end: video.buffered.end(i) });
		}
		ranges.sort((a, b) => a.start - b.start);

		const merged = [];
		for (const r of ranges) {
			const last = merged[merged.length - 1];
			if (!last || r.start > last.end + 0.01) merged.push({ ...r });
			else last.end = Math.max(last.end, r.end);
		}
		return merged;
	}

	function updateVideoBufferState() {
		if (!videoEl || !Number.isFinite(videoEl.duration) || videoEl.duration <= 0) {
			bufferedRanges = [];
			bufferedPercent = 0;
			playedPercent = 0;
			bufferedText = '0% 로드';
			downloadSpeedText = '-';
			lastBufferSample = null;
			return;
		}

		const duration = videoEl.duration;
		const merged = getMergedBufferedRanges(videoEl);
		let totalBufferedSeconds = 0;

		bufferedRanges = merged.map((r) => {
			totalBufferedSeconds += Math.max(0, r.end - r.start);
			return {
				left: (Math.max(0, r.start) / duration) * 100,
				width: (Math.max(0, r.end - r.start) / duration) * 100
			};
		});

		bufferedPercent = Math.min(100, (totalBufferedSeconds / duration) * 100);
		playedPercent = Math.min(100, (Math.max(0, videoEl.currentTime) / duration) * 100);
		bufferedText = `${bufferedPercent.toFixed(1)}% 로드`;

		const totalSize = getFileSizeBytes(previewFile);
		if (totalSize <= 0) {
			downloadSpeedText = '크기 정보 없음';
			lastBufferSample = null;
			return;
		}

		const estimatedLoadedBytes = Math.min(totalSize, (totalBufferedSeconds / duration) * totalSize);
		const now = performance.now();
		if (!lastBufferSample) {
			lastBufferSample = { t: now, bytes: estimatedLoadedBytes };
			downloadSpeedText = '측정 중...';
			return;
		}

		const dt = (now - lastBufferSample.t) / 1000;
		if (dt < 0.25) return;

		const db = Math.max(0, estimatedLoadedBytes - lastBufferSample.bytes);
		const bps = db / dt;
		downloadSpeedText = bps > 0 ? `${formatBytes(bps)}/s` : '대기 중';
		lastBufferSample = { t: now, bytes: estimatedLoadedBytes };
	}

	function updateImageAspectRatio(url) {
		const img = new Image();
		img.onload = () => {
			if (img.naturalWidth > 0 && img.naturalHeight > 0) {
				previewAspectRatio = img.naturalWidth / img.naturalHeight;
			}
		};
		img.src = url;
	}

	async function loadFolder(folderId, resetBreadcrumb = false) {
		loading = true;
		error = '';
		items = [];
		currentFolderId = folderId;
		selected = [];
		searchMode = false;

		try {
			const res = await listFbFiles(folderId ?? '/');
			items = res.items;

			if (resetBreadcrumb) {
				breadcrumb = [{ id: null, name: '홈' }];
			}
		} catch (e) {
			error = e.message ?? '파일 목록을 불러오는 데 실패했습니다.';
		} finally {
			loading = false;
		}
	}

	async function navigateTo(index) {
		const crumb = breadcrumb[index];
		breadcrumb = breadcrumb.slice(0, index + 1);
		await loadFolder(crumb.id);
	}

	/** fb 경로로 바로 이동 (검색 결과용) */
	async function goToPath(path) {
		const parts = path.split('/').filter(Boolean);
		breadcrumb = [{ id: null, name: '홈' }, ...parts.map((n, i) => ({ id: '/' + parts.slice(0, i + 1).join('/'), name: n }))];
		query = '';
		await loadFolder(parts.length ? path : null);
	}

	function onSearchInput() {
		clearTimeout(searchTimer);
		const q = query.trim();
		if (q.length < 3) {
			if (searchMode) loadFolder(currentFolderId);
			return;
		}
		searchTimer = setTimeout(async () => {
			loading = true;
			error = '';
			try {
				const res = await searchFb(q, currentFolderId ?? '/');
				items = res.items;
				selected = [];
				searchMode = true;
			} catch (e) {
				error = e.message;
			} finally {
				loading = false;
			}
		}, 350);
	}

	async function openResult(item) {
		if (item.isFolder) await goToPath(item.id);
		else if (searchMode) await goToPath(item.dir);
		else openPreview(item);
	}

	const fbPath = (name) => `${(currentFolderId ?? '/').replace(/\/$/, '')}/${name}`;

	async function newFolder() {
		const name = prompt('새 폴더 이름')?.trim();
		if (!name) return;
		try {
			await mkdirFb(fbPath(name));
			await loadFolder(currentFolderId);
		} catch (e) {
			error = e.message;
		}
	}

	async function removeItem(item) {
		if (!confirm(`'${item.name}' ${item.isFolder ? '폴더와 하위 파일을 모두 ' : ''}삭제할까요?`)) return;
		try {
			await deleteFb(item.id);
			await loadFolder(currentFolderId);
		} catch (e) {
			error = e.message;
		}
	}

	async function renameItem(item) {
		const name = prompt('새 이름', item.name)?.trim();
		if (!name || name === item.name) return;
		try {
			await renameFb(item.id, name);
			await loadFolder(currentFolderId);
		} catch (e) {
			error = e.message;
		}
	}

	async function bulkDelete() {
		if (!confirm(`선택한 ${selItems.length}개 항목을 삭제할까요? (폴더는 하위 파일 포함)`)) return;
		const failed = [];
		for (const it of selItems) {
			try { await deleteFb(it.id); } catch (e) { failed.push(`${it.name}: ${e.message}`); }
		}
		if (failed.length) error = failed.join(' / ');
		await loadFolder(currentFolderId);
	}

	function bulkZip() {
		const a = document.createElement('a');
		a.href = getFbZipUrl(selItems.map((i) => i.id));
		a.download = '';
		a.click();
	}

	function afterMove() {
		moveDlg = null;
		loadFolder(currentFolderId);
	}

	/** entries: [{ file, rel }] — rel은 현재 폴더 기준 상대 경로 (하위 폴더 포함 가능) */
	async function uploadEntries(entries) {
		const base = (currentFolderId ?? '/').replace(/\/$/, '');
		// 하위 폴더 먼저 생성 (이미 있으면 409 → 무시)
		const dirs = new Set();
		for (const { rel } of entries) {
			const segs = rel.split('/').slice(0, -1);
			segs.forEach((_, i) => dirs.add(segs.slice(0, i + 1).join('/')));
		}
		for (const d of [...dirs].sort((a, b) => a.length - b.length)) {
			try { await mkdirFb(`${base}/${d}`); } catch { /* 이미 존재 */ }
		}
		// 동시 업로드 3개로 제한
		const queue = [...entries];
		const worker = async () => {
			for (let e; (e = queue.shift()); ) {
				const u = { name: e.rel, progress: 0, error: '' };
				uploads = [...uploads, u];
				const patch = (o) => (uploads = uploads.map((x) => (x === u ? Object.assign(u, o) : x)));
				try {
					await uploadFbFile(`${base}/${e.rel}`, e.file, (p) => patch({ progress: p }));
					patch({ progress: 1 });
				} catch (err) {
					patch({ error: err.message });
				}
			}
		};
		await Promise.all([worker(), worker(), worker()]);
		uploads = uploads.filter((u) => u.error);
		await loadFolder(currentFolderId);
	}

	async function handleUpload(e) {
		const files = [...e.target.files];
		e.target.value = '';
		await uploadEntries(files.map((f) => ({ file: f, rel: f.webkitRelativePath || f.name })));
	}

	async function readEntry(entry, prefix = '') {
		if (entry.isFile) {
			const file = await new Promise((res, rej) => entry.file(res, rej));
			return [{ file, rel: prefix + entry.name }];
		}
		const reader = entry.createReader();
		const kids = [];
		for (let batch; (batch = await new Promise((res, rej) => reader.readEntries(res, rej))).length; ) kids.push(...batch);
		return (await Promise.all(kids.map((k) => readEntry(k, `${prefix}${entry.name}/`)))).flat();
	}

	async function handleDrop(e) {
		dragOver = false;
		if (searchMode || !e.dataTransfer.types.includes('Files')) return;
		e.preventDefault();
		const entries = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
		const list = (await Promise.all(entries.map((en) => readEntry(en)))).flat();
		if (list.length) await uploadEntries(list);
	}

	async function openPreview(file) {
		previewFile = file;
		previewUrl = contentUrl(file);
		previewAspectRatio = 16 / 9;
		videoEl = null;
		bufferedRanges = [];
		bufferedPercent = 0;
		playedPercent = 0;
		downloadSpeedText = '측정 중...';
		bufferedText = '0% 로드';
		lastBufferSample = null;

		if (file?.mimeType?.startsWith('image/')) {
			updateImageAspectRatio(previewUrl);
		}
	}

	function closePreview() {
		previewFile = null;
		previewUrl = '';
		videoEl = null;
		bufferedRanges = [];
		bufferedPercent = 0;
		playedPercent = 0;
		downloadSpeedText = '-';
		bufferedText = '0% 로드';
		lastBufferSample = null;
	}

	function handleVideoLoadedMetadata() {
		if (videoEl?.videoWidth > 0 && videoEl?.videoHeight > 0) {
			previewAspectRatio = videoEl.videoWidth / videoEl.videoHeight;
		}
		updateVideoBufferState();
	}

	function isImage(mimeType) {
		return mimeType?.startsWith('image/');
	}

	function isVideo(mimeType) {
		return mimeType?.startsWith('video/');
	}

	function isMediaWithAspect(mimeType) {
		return isImage(mimeType) || isVideo(mimeType);
	}

	function isPreviewable(mimeType) {
		return (
			isImage(mimeType) ||
			isVideo(mimeType) ||
			mimeType === 'application/pdf' ||
			mimeType?.startsWith('text/')
		);
	}

	onMount(() => loadFolder(null, true));
</script>

<svelte:head>
	<title>Drive - Home Server</title>
</svelte:head>

<div class="module-page" class:mobile={$device.isMobile} class:tablet={$device.isTablet}>
	<div class="module-header">
		<h1 class="module-title">Drive</h1>
		
			<input type="file" multiple hidden bind:this={fileInput} onchange={handleUpload} />
			<input type="file" webkitdirectory hidden bind:this={folderInput} onchange={handleUpload} />
			<div class="header-actions">
				<button class="btn-primary" onclick={() => fileInput.click()}>
					<Upload size={16} strokeWidth={1.75} /> 업로드
				</button>
				<button class="btn-secondary" onclick={() => folderInput.click()}>
					<FolderUp size={16} strokeWidth={1.75} /> 폴더 업로드
				</button>
				<button class="btn-secondary" onclick={newFolder}>
					<FolderPlus size={16} strokeWidth={1.75} /> 새 폴더
				</button>
			</div>
		
	</div>

	
		<div class="toolbar">
			<div class="search-bar">
				<input type="text" placeholder="검색 (3자 이상)" bind:value={query} oninput={onSearchInput} />
				{#if searchMode}
					<button class="icon-btn" onclick={() => { query = ''; loadFolder(currentFolderId); }} aria-label="검색 해제"><X size={16} strokeWidth={1.75} /></button>
				{/if}
			</div>
			<label class="select-field">정렬
				<select bind:value={sortKey}>
					{#each SORTS as o (o.value)}<option value={o.value}>{o.label}</option>{/each}
				</select>
			</label>
			<label class="select-field">분류
				<select bind:value={groupBy}>
					{#each GROUPS as o (o.value)}<option value={o.value}>{o.label}</option>{/each}
				</select>
			</label>
			<button class="icon-btn" onclick={() => (view = view === 'list' ? 'grid' : 'list')} title="보기 전환" aria-label="보기 전환">
				{#if view === 'list'}<LayoutGrid size={16} strokeWidth={1.75} />{:else}<List size={16} strokeWidth={1.75} />{/if}
			</button>
		</div>
	

	<!-- Breadcrumb -->
	<nav class="breadcrumb">
		{#each breadcrumb as crumb, i}
			{#if i < breadcrumb.length - 1}
				<button class="crumb-btn" class:drop-hover={dropTarget === (crumb.id ?? '/')} onclick={() => navigateTo(i)} {...dropProps(crumb.id ?? '/')}>{crumb.name}</button>
				<span class="crumb-sep">/</span>
			{:else}
				<span class="crumb-current">{crumb.name}</span>
			{/if}
		{/each}
	</nav>

	{#each uploads as u (u)}
		<div class="upload-row" class:failed={u.error}>
			<span class="upload-name">{u.name}</span>
			{#if u.error}<span>{u.error}</span>{:else}<progress value={u.progress} max="1"></progress>{/if}
		</div>
	{/each}

	<!-- Error -->
	{#if error}
		<div class="error-banner">{error}</div>
	{/if}

	<div class="sel-bar" class:idle={!selected.length} inert={!selected.length}>
			<span>{selected.length}개 선택</span>
			<button class="btn-secondary" onclick={bulkZip}><PackageOpen size={16} strokeWidth={1.75} /> ZIP 다운로드</button>
			<button class="btn-secondary" onclick={() => (moveDlg = { items: selected, action: 'move' })}><FolderInput size={16} strokeWidth={1.75} /> 이동</button>
			<button class="btn-secondary" onclick={() => (moveDlg = { items: selected, action: 'copy' })}><Copy size={16} strokeWidth={1.75} /> 복사</button>
			<button class="btn-danger" onclick={bulkDelete}><Trash2 size={16} strokeWidth={1.75} /> 삭제</button>
			<button class="btn-cancel" onclick={() => (selected = [])}>선택 해제</button>
	</div>

	<!-- File list -->
	<!-- svelte-ignore a11y_no_static_element_interactions -->
	<div
		class="file-list module-container"
		class:drag-over={dragOver}
		bind:this={listEl}
		onmousedown={onBandStart}
		ondragover={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); dragOver = true; } }}
		ondragleave={() => (dragOver = false)}
		ondrop={handleDrop}
	>
		{#if loading && items.length === 0}
			<div class="loading-state">불러오는 중...</div>
		{:else if items.length === 0 && !loading && parentId === null}
			<div class="empty-state">파일이 없습니다.</div>
		{:else if view === 'grid'}
			{#if parentId !== null && !searchMode}
				<div class="grid">
					<div class="card" class:drop-hover={dropTarget === parentId} data-id=".." role="none" onclick={() => $device.isMobile && goUp()} ondblclick={goUp} {...dropProps(parentId)}>
						<span class="card-main"><span class="thumb"><Folder size={36} strokeWidth={1.25} /></span><span class="card-name"><span class="base">..</span></span></span>
					</div>
				</div>
			{/if}
			{#each sections as g (g.key)}
				{#if g.label}<div class="group-title">{g.label} <span>{g.items.length}</span></div>{/if}
				<div class="grid">
					{#each g.items as item (item.id)}
						<div class="card" class:sel={selected.includes(item.id)} class:drop-hover={dropTarget === item.id} role="none" {...itemProps(item)}>
							<input type="checkbox" class="card-check" checked={selected.includes(item.id)} onchange={() => toggleSel(item.id)} aria-label="선택" />
							<button class="card-main" tabindex="-1">
								<span class="thumb">
									{#if hasThumb(item)}
										<img src={getFbThumbUrl(item.id)} alt="" loading="lazy" />
									{:else}
										<svelte:component this={getIcon(item.mimeType)} size={36} strokeWidth={1.25} />
									{/if}
								</span>
								<span class="card-name" title={item.name}><span class="base">{splitExt(item).base}</span><span class="ext">{splitExt(item).ext}</span></span>
							</button>
						</div>
					{/each}
				</div>
			{/each}
		{:else}
			<table class="file-table">
				<thead>
					<tr>
						
							<th class="col-check"><input type="checkbox" checked={allSelected} onchange={toggleAll} aria-label="전체 선택" /></th>
						
						<th class="col-name">이름</th>
						<th class="col-date">날짜</th>
						<th class="col-size">크기</th>
						<th class="col-action"></th>
					</tr>
				</thead>
				<tbody>
					{#if parentId !== null && !searchMode}
						<tr class="file-row parent-row" class:drop-hover={dropTarget === parentId} data-id=".." onclick={() => $device.isMobile && goUp()} ondblclick={goUp} {...dropProps(parentId)}>
							<td class="col-check"></td>
							<td class="col-name" colspan="4">
								<span class="item-btn folder-btn"><span class="item-icon"><Folder size={16} strokeWidth={1.75} /></span><span class="item-name">..</span></span>
							</td>
						</tr>
					{/if}
					{#each sections as g (g.key)}
					{#if g.label}
						<tr class="group-row"><td colspan="5">{g.label} <span>{g.items.length}</span></td></tr>
					{/if}
					{#each g.items as item (item.id)}
						<tr class="file-row" class:folder={item.isFolder} class:sel={selected.includes(item.id)} class:drop-hover={dropTarget === item.id} {...itemProps(item)}>
							
								<td class="col-check"><input type="checkbox" checked={selected.includes(item.id)} onchange={() => toggleSel(item.id)} aria-label="선택" /></td>
							
							<td class="col-name">
								{#if item.isFolder}
									<button class="item-btn folder-btn" tabindex="-1">
										<span class="item-icon"><svelte:component this={getIcon(item.mimeType)} size={16} strokeWidth={1.75} /></span>
										<span class="item-name">{item.name}</span>
									</button>
								{:else}
									<button
										class="item-btn file-btn"
										tabindex="-1"
									>
										<span class="item-icon"><svelte:component this={getIcon(item.mimeType)} size={16} strokeWidth={1.75} /></span>
										<span class="item-name">{item.name}</span>
									</button>
								{/if}
								{#if searchMode}<div class="item-dir">{item.dir}</div>{/if}
							</td>
							<td class="col-date">{formatDate(item.takenAt ?? item.modifiedTime)}</td>
							<td class="col-size">{formatSize(item.size)}</td>
							<td class="col-action">
								{#if isEditable(item)}
									<button class="icon-btn" title="편집" aria-label="편집" onclick={() => (editorFile = item)}><FilePen size={16} strokeWidth={1.75} /></button>
								{/if}
								
									<button class="icon-btn" title="이름 변경" aria-label="이름 변경" onclick={() => renameItem(item)}><Pencil size={16} strokeWidth={1.75} /></button>
								
								{#if !item.isFolder}
									<a
										href={contentUrl(item, true)}
										download={item.name}
										class="icon-btn"
										title="다운로드"
									aria-label="다운로드"><Download size={16} strokeWidth={1.75} /></a>
								{:else}
									<a href={getFbZipUrl([item.id])} class="icon-btn" title="ZIP 다운로드" aria-label="ZIP 다운로드"><Download size={16} strokeWidth={1.75} /></a>
								{/if}
								
									<button class="icon-btn danger" title="삭제" aria-label="삭제" onclick={() => removeItem(item)}><Trash2 size={16} strokeWidth={1.75} /></button>
								
							</td>
						</tr>
					{/each}
					{/each}
				</tbody>
			</table>
			{#if items.length === 0}<div class="empty-state">파일이 없습니다.</div>{/if}

		{/if}
	</div>
</div>

<svelte:window onkeydown={onKey} />
{#if band}
	<div class="band" style="left:{Math.min(band.x1, band.x2)}px;top:{Math.min(band.y1, band.y2)}px;width:{Math.abs(band.x2 - band.x1)}px;height:{Math.abs(band.y2 - band.y1)}px"></div>
{/if}

{#if moveDlg}
	<FbMoveDialog items={moveDlg.items} action={moveDlg.action} start={currentFolderId ?? '/'} onclose={() => (moveDlg = null)} ondone={afterMove} />
{/if}
{#if editorFile}
	<FbTextEditor file={editorFile} onclose={() => { editorFile = null; loadFolder(currentFolderId); }} />
{/if}

<!-- Preview Modal -->
{#if previewFile}
	<!-- svelte-ignore a11y_click_events_have_key_events a11y_no_static_element_interactions -->
	<div role="none" class="preview-overlay" onclick={closePreview}>
		<div
			role="none"
			class="preview-modal"
			class:media-preview={isMediaWithAspect(previewFile?.mimeType)}
			style={`--preview-aspect-ratio: ${previewAspectRatio};`}
			onclick={(e) => e.stopPropagation()}
		>
			<div class="preview-header">
				<span class="preview-title">{previewFile.name}</span>
				<div class="preview-actions">
					<a href={contentUrl(previewFile, true)} download={previewFile.name} class="preview-download-btn">다운로드</a>
					<button class="preview-close-btn" onclick={closePreview} aria-label="닫기"><X size={16} strokeWidth={1.75} /></button>
				</div>
			</div>
			<div class="preview-body">
				{#if isImage(previewFile.mimeType)}
					<img src={previewUrl} alt={previewFile.name} class="preview-image" />
				{:else if isVideo(previewFile.mimeType)}
					<div class="preview-video-wrap">
						<video
							src={previewUrl}
							controls
							autoplay
							class="preview-video"
							bind:this={videoEl}
							onloadedmetadata={handleVideoLoadedMetadata}
							onprogress={updateVideoBufferState}
							onseeking={updateVideoBufferState}
							onseeked={updateVideoBufferState}
							ontimeupdate={updateVideoBufferState}
						>
							<track kind="captions">
							브라우저가 비디오 태그를 지원하지 않습니다.
						</video>
						<div class="buffer-panel">
							<div class="buffer-bar" role="img" aria-label={`비디오 버퍼 상태: ${bufferedText}`}>
								{#each bufferedRanges as range, idx (idx)}
									<span
										class="buffer-range"
										style={`left: ${range.left}%; width: ${range.width}%;`}
									></span>
								{/each}
								<span class="buffer-playhead" style={`left: ${playedPercent}%;`}></span>
							</div>
							<div class="buffer-meta">
								<span>{bufferedText}</span>
								<span>다운로드 속도: {downloadSpeedText}</span>
							</div>
						</div>
					</div>
				{:else if previewFile.mimeType === 'application/pdf'}
					<iframe src={previewUrl} title={previewFile.name} class="preview-iframe"></iframe>
				{:else}
					<div class="preview-unsupported">미리보기를 지원하지 않는 형식입니다.</div>
				{/if}
			</div>
		</div>
	</div>
{/if}

<style>
	.module-page {
		padding: 24px;
		max-width: 1200px;
		margin: 0 auto;
	}

	.module-header {
		margin-bottom: 16px;
		display: flex;
		align-items: center;
		gap: 12px;
		flex-wrap: wrap;
	}
	.header-actions { display: flex; gap: 8px; margin-left: auto; flex-wrap: wrap; }
	.toolbar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
	.search-bar { display: flex; gap: 6px; flex: 1; min-width: 160px; max-width: 360px; }
	.search-bar input { flex: 1; padding: 4px 10px; border: 1px solid var(--border-color); border-radius: var(--radius-md); background: var(--bg-secondary); color: var(--text-primary); font-size: 0.9rem; }
	.select-field { display: inline-flex; align-items: center; gap: 6px; font-size: 0.85rem; color: var(--text-secondary); }
	.select-field select { padding: 4px 8px; border: 1px solid var(--border-color); border-radius: var(--radius-md); background: var(--bg-secondary); color: var(--text-primary); font-size: 0.9rem; }
	.group-title, .group-row td { font-weight: 600; font-size: 0.85rem; color: var(--text-secondary); padding: 14px 12px 6px; border-bottom: 1px solid var(--border-color); }
	.group-title span, .group-row td span { font-weight: 300; color: var(--text-tertiary); margin-left: 4px; }
	.group-row:hover td { background: transparent; }
	.col-action :global(.icon-btn) { padding: 4px; transform: none; }
	.col-action :global(.icon-btn):hover { transform: none; }
	.col-action { display: table-cell; }
	.sel-bar :global(button) { padding: 6px 14px; }
	.file-list { min-height: 60vh; }
	.file-row, .card { user-select: none; }
	.file-row.parent-row { cursor: pointer; }
	:global(.drop-hover) { outline: 2px solid var(--primary); outline-offset: -2px; background: var(--primary-weak); }
	.file-row.drop-hover td { background: var(--primary-weak); }
	.card.drop-hover .thumb { background: var(--primary-weak); }
	.band { position: fixed; z-index: 900; pointer-events: none; border: 1px solid var(--primary); background: color-mix(in srgb, var(--primary), transparent 70%); }
	.sel-bar.idle { visibility: hidden; }
	.sel-bar { min-height: 44px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; font-size: 0.85rem; }
	.sel-bar span { font-weight: 600; margin-right: 4px; }
	.file-list.drag-over { outline: 2px dashed var(--accent); outline-offset: -2px; }
	.col-check { width: 32px; padding-right: 0 !important; }
	.card-check, .col-check input { width: 24px; height: 24px; }
	.file-row.sel td { background: var(--bg-tertiary); }
	.item-dir { font-size: 0.75rem; color: var(--text-tertiary); padding-left: 24px; }
	.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 16px 12px; padding: 12px 0; }
	.card { position: relative; }
	.card-check { position: absolute; top: 6px; left: 6px; z-index: 1; }
	.card-main { display: block; width: 100%; background: none; border: none; padding: 0; cursor: pointer; color: var(--text-primary); text-align: left; }
	.thumb { display: flex; align-items: center; justify-content: center; width: 100%; aspect-ratio: 16 / 10; overflow: hidden; border-radius: var(--radius-md); background: var(--bg-tertiary); color: var(--text-secondary); }
	.card.sel .thumb { outline: 2px solid var(--primary); outline-offset: -2px; }
	.thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
	.card-name { display: flex; margin-top: 6px; font-size: 0.8rem; min-width: 0; }
	.card-name .base { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
	.card-name .ext { flex-shrink: 0; white-space: nowrap; }
	.upload-row {
		display: flex;
		align-items: center;
		gap: 12px;
		font-size: 0.85rem;
		margin-bottom: 8px;
	}
	.upload-row.failed { color: var(--text-danger); }
	.upload-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 50%; }
	.upload-row progress { flex: 1; }

	.module-title {
		font-size: 1.5rem;
		font-weight: 700;
		display: flex;
		align-items: center;
		gap: 8px;
		margin: 0;
	}

	/* Breadcrumb */
	.breadcrumb {
		display: flex;
		align-items: center;
		gap: 4px;
		font-size: 0.9rem;
		margin-bottom: 16px;
		flex-wrap: wrap;
	}

	.crumb-btn {
		background: none;
		border: none;
		color: var(--primary-color);
		cursor: pointer;
		padding: 2px 4px;
		border-radius: var(--radius-sm);
		font-size: inherit;
	}
	.crumb-btn:hover { text-decoration: underline; }

	.crumb-sep { color: var(--text-tertiary); }
	.crumb-current { color: var(--text-primary); font-weight: 500; }

	/* Error */
	.error-banner {
		background: var(--bg-danger);
		border: 1px solid color-mix(in srgb, var(--text-danger), white 65%);
		border-radius: var(--radius-md);
		padding: 12px 16px;
		color: var(--text-danger);
		margin-bottom: 16px;
		font-size: 0.9rem;
	}

	/* File table */
	.file-table {
		width: 100%;
		border-collapse: collapse;
		font-size: 0.92rem;
	}

	.file-table th {
		text-align: left;
		padding: 10px 12px;
		border-bottom: 2px solid var(--border-color);
		color: var(--text-secondary);
		font-weight: 600;
		white-space: nowrap;
	}

	.file-row td {
		padding: 8px 12px;
		border-bottom: 1px solid var(--border-color);
		vertical-align: middle;
	}

	.file-row:hover td { background: var(--bg-tertiary); }

	.col-name { width: 100%; }
	.col-date { white-space: nowrap; color: var(--text-tertiary); min-width: 90px; }
	.col-size { white-space: nowrap; color: var(--text-tertiary); min-width: 70px; text-align: right; }
	.col-action { min-width: 40px; text-align: center; white-space: nowrap; line-height: 1; }

	.item-btn {
		background: none;
		border: none;
		display: flex;
		align-items: center;
		gap: 8px;
		cursor: pointer;
		padding: 2px 0;
		font-size: inherit;
		text-align: left;
		width: 100%;
	}

	.folder-btn { color: var(--text-info); font-weight: 500; }
	.folder-btn:hover .item-name { text-decoration: underline; }

	.file-btn { color: var(--text-primary); }
	.file-btn:not([disabled]):hover .item-name { text-decoration: underline; }
	.file-btn[disabled] { cursor: default; opacity: 0.85; }

	.item-icon { font-size: 1.1rem; flex-shrink: 0; }

	/* Load more */
	.loading-state, .empty-state {
		padding: 40px;
		text-align: center;
		color: var(--text-tertiary);
	}

	/* Preview Modal */
	.preview-overlay {
		position: fixed;
		inset: 0;
		background: color-mix(in srgb, var(--color-main-1), transparent 40%);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 1000;
	}

	.preview-modal {
		background: var(--bg-white);
		border-radius: var(--radius-md);
		width: 90vw;
		max-width: 1000px;
		height: 85vh;
		display: flex;
		flex-direction: column;
		overflow: hidden;
		box-shadow: var(--shadow-lg);
	}

	.preview-modal.media-preview {
		width: min(90vw, calc(85vh * var(--preview-aspect-ratio)));
		height: min(85vh, calc(90vw / var(--preview-aspect-ratio)));
	}

	.preview-header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 14px 20px;
		border-bottom: 1px solid var(--border-color);
		gap: 12px;
	}

	.preview-title {
		font-weight: 600;
		font-size: 0.95rem;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.preview-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }

	.preview-download-btn {
		padding: 6px 14px;
		background: var(--button-bg);
		color: var(--button-text);
		border-radius: var(--radius-sm);
		text-decoration: none;
		font-size: 0.85rem;
	}

	.preview-close-btn {
		background: none;
		border: none;
		font-size: 1.1rem;
		cursor: pointer;
		color: var(--text-secondary);
		padding: 4px 8px;
		border-radius: var(--radius-sm);
	}
	.preview-close-btn:hover { background: var(--bg-tertiary); }

	.preview-body {
		flex: 1;
		overflow: auto;
		display: flex;
		align-items: center;
		justify-content: center;
	}
	.preview-image { width: 100%; height: 100%; object-fit: contain; }

	.preview-video-wrap {
		width: 100%;
		height: 100%;
		display: grid;
		grid-template-rows: minmax(0, 1fr) auto;
	}

	.preview-video {
		width: 100%;
		height: 100%;
		max-height: 100%;
		background: var(--color-main-1);
		object-fit: contain;
	}

	.buffer-panel {
		padding: 10px 14px 12px;
		border-top: 1px solid var(--border-color);
		background: var(--bg-primary);
	}

	.buffer-bar {
		position: relative;
		height: 8px;
		border-radius: var(--radius-md);
		background: var(--bg-tertiary-dark);
		overflow: hidden;
	}

	.buffer-range {
		position: absolute;
		top: 0;
		height: 100%;
		background: var(--bg-info);
	}

	.buffer-playhead {
		position: absolute;
		top: -2px;
		bottom: -2px;
		width: 2px;
		background: var(--text-primary);
		transform: translateX(-50%);
	}

	.buffer-meta {
		margin-top: 8px;
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 12px;
		font-size: 0.8rem;
		color: var(--text-secondary);
	}
	.preview-iframe { width: 100%; height: 100%; border: none; }
	.preview-unsupported { padding: 40px; text-align: center; color: var(--text-tertiary); }

	/* Mobile */
	.module-page.mobile { padding: 16px; }
	.module-page.mobile .file-table th.col-date,
	.module-page.mobile .file-row td.col-date,
	.module-page.mobile .file-table th.col-size,
	.module-page.mobile .file-row td.col-size { display: none; }

	@media (max-width: 767px) {
		.preview-modal.media-preview {
			width: 95vw;
			height: min(80vh, calc(95vw / var(--preview-aspect-ratio)));
		}

		.buffer-meta {
			flex-direction: column;
			align-items: flex-start;
			gap: 4px;
		}
	}
</style>
