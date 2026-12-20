import { env } from '$env/dynamic/private';

export const trailingSlash = 'ignore'; // 기본값 'never'면 /slides/ 가 /slides 로 리다이렉트됨

// 인증은 hooks.server.js(authorizationHandle)가 이미 처리. 여기선 md-to-slide로 전달만 한다.
const handler = async ({ request, url }) => {
	if (url.pathname === '/slides') return new Response(null, { status: 308, headers: { location: '/slides/' + url.search } });
	const headers = new Headers();
	for (const k of ['content-type', 'if-none-match', 'accept', 'range']) {
		const v = request.headers.get(k);
		if (v) headers.set(k, v);
	}
	headers.set('x-proxy-secret', env.MD2S_SECRET ?? '');
	const hasBody = !['GET', 'HEAD'].includes(request.method);
	const res = await fetch(env.MD2S_URL + url.pathname + url.search, {
		method: request.method,
		headers,
		body: hasBody ? request.body : undefined,
		duplex: 'half',
		redirect: 'manual'
	});
	const out = new Headers(res.headers);
	out.delete('content-encoding');
	out.delete('content-length');
	return new Response(res.body, { status: res.status, headers: out });
};

export const GET = handler;
export const PUT = handler;
export const DELETE = handler;
