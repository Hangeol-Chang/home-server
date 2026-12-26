// 서재(독후감) API
import { buildUrl, ENDPOINTS, apiGet, apiPost } from './config.js';

const API_BASE = buildUrl(ENDPOINTS.library);

export async function getGraph() {
	return apiGet(`${API_BASE}/graph`);
}

export async function getNote(path) {
	return apiGet(`${API_BASE}/note`, { path });
}

export async function saveNote({ path, content }) {
	return apiPost(`${API_BASE}/note`, { path, content });
}

export async function searchBooks(q) {
	return apiGet(`${API_BASE}/search`, { q });
}

export async function createReview(review) {
	return apiPost(`${API_BASE}/review`, review);
}

export async function linkBook(book) {
	return apiPost(`${API_BASE}/book`, book);
}
