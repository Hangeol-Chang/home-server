// vite의 /api 프록시는 SvelteKit hooks를 거치지 않으므로, 프록시 앞에서 로그인 세션을 검사한다.
import { getToken } from '@auth/core/jwt';

const COOKIE = 'authjs.session-token'; // hooks.server.js의 cookies.sessionToken.name과 동일해야 함

export function apiAuth(secret, allowedEmails = '') {
	const allowed = new Set(
		allowedEmails.split(',').map((e) => e.trim().toLowerCase()).filter(Boolean)
	);
	const guard = async (req, res, next) => {
		if (!req.url.startsWith('/api')) return next();
		// 폰에서 오는 입금 알림: FastAPI가 X-Token으로 따로 검사
		if (req.method === 'POST' && req.url === '/api/bank-notification') return next();
		const token = secret
			? await getToken({ req, secret, cookieName: COOKIE, salt: COOKIE }).catch(() => null)
			: null;
		if (allowed.has(token?.email?.toLowerCase())) return next();
		res.statusCode = 401;
		res.setHeader('Content-Type', 'application/json');
		res.end('{"detail":"login required"}');
	};
	const use = (server) => {
		server.middlewares.use(guard);
	};
	return { name: 'api-auth', configureServer: use, configurePreviewServer: use, guard };
}
