const NO_FOLDER = '폴더 없음';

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
			name: year || NO_FOLDER,
			books: books.sort((a, b) =>
				(b.read_date ?? '').localeCompare(a.read_date ?? '', undefined, { numeric: true })
			)
		}));
}
