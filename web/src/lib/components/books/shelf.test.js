// node src/lib/components/books/shelf.test.js
import assert from 'node:assert/strict';
import { groupByYear, gridStyle, loadView, saveView } from './shelf.js';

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

// 실제 폴더명이 '폴더 없음'이어도 key(year)는 겹치지 않는다
const clash = groupByYear([file(`${root}/폴더 없음/a.md`), file(`${root}/b.md`)]);
assert.equal(new Set(clash.map((g) => g.year)).size, 2);

// 뷰 저장/복원, 저장소가 막혀도 동작
const store = new Map();
const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
assert.equal(loadView(storage), 'graph');
saveView('grid', storage);
assert.equal(loadView(storage), 'grid');
saveView('graph', storage);
assert.equal(loadView(storage), 'graph');
const blocked = {
	getItem: () => {
		throw new Error('blocked');
	},
	setItem: () => {
		throw new Error('blocked');
	}
};
assert.equal(loadView(blocked), 'graph');
assert.doesNotThrow(() => saveView('grid', blocked));

// 배경 격자: 칸은 zoom에 비례하고, 타일 가운데의 선이 pan(원점)을 지난다
for (const [zoom, panX, panY] of [
	[1, 0, 0],
	[0.2, 137, -41],
	[3, -500, 260]
]) {
	const { size, position } = gridStyle(zoom, panX, panY);
	const [w, h] = size.split(' ').map(parseFloat);
	const [x, y] = position.split(' ').map(parseFloat);
	assert.equal(w, 80 * zoom);
	assert.equal(h, 80 * zoom);
	assert.ok(Math.abs(x + w / 2 - panX) < 1e-9);
	assert.ok(Math.abs(y + h / 2 - panY) < 1e-9);
}

console.log('shelf ok');
