const NO_FOLDER = '폴더 없음';
const VIEW_KEY = 'books-view';
const GRID_CELL = 80; // 배경 점선 격자 한 칸 (zoom 1 기준 px)

/** 저장된 뷰. 저장소가 막힌 브라우저에서는 'graph' */
export function loadView(storage) {
	try {
		return (storage ?? localStorage).getItem(VIEW_KEY) === 'grid' ? 'grid' : 'graph';
	} catch {
		return 'graph';
	}
}

export function saveView(view, storage) {
	try {
		(storage ?? localStorage).setItem(VIEW_KEY, view);
	} catch {
		// 기억만 못 할 뿐 전환은 된다
	}
}

/** 격자 선은 타일 가운데에 있으므로 반 칸 당겨야 선이 원점(pan)을 지난다 */
export function gridStyle(zoom, panX, panY) {
	const cell = GRID_CELL * zoom;
	return { size: `${cell}px ${cell}px`, position: `${panX - cell / 2}px ${panY - cell / 2}px` };
}

/**
 * 독후감 노드를 서재 바로 아래 연도 폴더별로 묶는다. 폴더도 책도 최신순이고,
 * 폴더 밖의 책과 읽은 달이 없는 책은 뒤로 간다 (빈 문자열이 내림차순에서 마지막).
 * @param {{ path: string, type: string, read_date: string | null }[]} nodes
 */
export function groupByYear(nodes) {
	const groups = new Map();
	for (const node of nodes) {
		if (node.type !== 'file') continue;
		const parts = node.path.split('/'); // 1_독서기록/<연도>/.../<파일>.md
		const year = parts.length > 2 ? parts[1] : '';
		if (!groups.has(year)) groups.set(year, []);
		groups.get(year).push(node);
	}
	return [...groups]
		.sort(([a], [b]) => b.localeCompare(a))
		.map(([year, books]) => ({
			year, // 묶음의 key. 실제 폴더명이 '폴더 없음'이어도 겹치지 않는다
			name: year || NO_FOLDER,
			books: books.sort((a, b) =>
				(b.read_date ?? '').localeCompare(a.read_date ?? '', undefined, { numeric: true })
			)
		}));
}
