// node api-auth.test.js
import assert from 'node:assert';
import { encode } from '@auth/core/jwt';
import { apiAuth } from './api-auth.js';

const secret = 'test-secret';
const salt = 'authjs.session-token';
const { guard } = apiAuth(secret, 'Me@x.com');
const cookie = async (email, opts = {}) =>
	`${salt}=${await encode({ token: { email }, secret, salt, ...opts })}`;

async function run(url, { method = 'GET', headers = {} } = {}) {
	const res = { statusCode: 200, setHeader() {}, end() {} };
	let passed = false;
	await guard({ url, method, headers }, res, () => (passed = true));
	return passed;
}

assert(!(await run('/api/asset-manager/transactions')));
assert(!(await run('/api/x', { headers: { cookie: `${salt}=junk` } })));
assert(!(await run('/api/x', { headers: { cookie: await cookie('other@x.com') } })));
assert(!(await run('/api/x', { headers: { cookie: await cookie('me@x.com', { maxAge: -60 }) } })));
assert(await run('/api/x', { headers: { cookie: await cookie('me@x.com') } }));
assert(await run('/api/bank-notification', { method: 'POST' }));
assert(!(await run('/api/bank-notification')));
assert(!(await run('/api/bank-notification/../x', { method: 'POST' })));
assert(await run('/login'));
console.log('ok');
