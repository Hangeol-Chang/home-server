import { test } from 'node:test';
import assert from 'node:assert/strict';
import { moveEpic } from './epic-move.js';

test('다른 열에 놓으면 상태만 저장한다', async () => {
	const calls = [];
	assert.equal(await moveEpic({ id: 3, status: '반복' }, '완료', async (...a) => calls.push(a)), true);
	assert.deepEqual(calls, [[3, { status: '완료' }]]);
});

test('같은 열이면 저장하지 않는다', async () => {
	const save = () => assert.fail('저장하면 안 됨');
	assert.equal(await moveEpic({ id: 3, status: '반복' }, '반복', save), false);
});

test('저장 실패는 원래 열에 두고 오류를 전달한다', async () => {
	const epic = { id: 3, status: '반복' };
	await assert.rejects(moveEpic(epic, '완료', () => Promise.reject(new Error('422'))), /422/);
	assert.equal(epic.status, '반복');
});
