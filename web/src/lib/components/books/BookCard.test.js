// node src/lib/components/books/BookCard.test.js
import assert from 'node:assert/strict';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { createServer } from 'vite';

const server = await createServer({
	configFile: false,
	plugins: [svelte()],
	server: { middlewareMode: true, hmr: false, ws: false },
	appType: 'custom',
	logLevel: 'error'
});
try {
	const { render } = await server.ssrLoadModule('svelte/server');
	const card = await server.ssrLoadModule('/src/lib/components/books/BookCard.svelte');
	const html = (book) => render(card.default, { props: { book } }).body;

	const full = html({ name: '미키7', cover: 'https://x/c', read_date: '2026-09' });
	assert.match(full, /<img[^>]+src="https:\/\/x\/c"/);
	assert.match(full, /미키7/);
	assert.match(full, /2026-09/);

	// 표지도 읽은 달도 없으면: 책 아이콘 자리표시와 제목만
	const bare = html({ name: '제목만', cover: null, read_date: null });
	assert.doesNotMatch(bare, /<img/);
	assert.match(bare, /<svg/);
	assert.match(bare, /제목만/);
	assert.doesNotMatch(bare, /card-date/);
} finally {
	await server.close();
}
console.log('card ok');
