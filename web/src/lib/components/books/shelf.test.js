// node src/lib/components/books/shelf.test.js
import assert from 'node:assert/strict';
import { groupByYear } from './shelf.js';

const folder = (path) => ({ path, type: 'folder', read_date: null });
const file = (path, read_date = null) => ({ path, type: 'file', read_date });
const shape = (nodes) => groupByYear(nodes).map((g) => [g.name, g.books.map((b) => b.path)]);
const root = '1_독서기록';

// 연도별 묶음, 폴더 최신순, 읽은 달 최신순 (없으면 마지막), 하위 폴더, 폴더 밖, 빈 폴더
assert.deepEqual(
	shape([
		folder(root),
		folder(`${root}/2026`),
		file(`${root}/2026/none.md`),
		file(`${root}/2026/mar.md`, '2026-03'),
		file(`${root}/2026/sub/dec.md`, '2026-12'),
		folder(`${root}/2027_1분기`),
		file(`${root}/2027_1분기/jan.md`, '2027-01'),
		folder(`${root}/2028`),
		file(`${root}/x.md`, '2029-01')
	]),
	[
		['2027_1분기', [`${root}/2027_1분기/jan.md`]],
		['2026', [`${root}/2026/sub/dec.md`, `${root}/2026/mar.md`, `${root}/2026/none.md`]],
		['폴더 없음', [`${root}/x.md`]]
	]
);
assert.deepEqual(shape([]), []);

console.log('shelf ok');

// 손으로 고친 0 없는 달도 순서가 맞아야 한다
const unpadded = ['2026-9', '2026-12'].map((read_date) => ({
	path: `1_독서기록/2026/${read_date}.md`,
	type: 'file',
	read_date
}));
assert.deepStrictEqual(
	groupByYear(unpadded)[0].books.map((b) => b.read_date),
	['2026-12', '2026-9']
);
