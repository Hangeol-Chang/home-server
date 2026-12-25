import { buildUrl, ENDPOINTS, apiGet } from './config.js';

const API_BASE = buildUrl(ENDPOINTS.invest);

export const ping = () => apiGet(`${API_BASE}/ping`);
