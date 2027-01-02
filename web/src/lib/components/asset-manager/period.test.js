import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
	periodRange,
	shiftPeriod,
	periodLabel,
	calendarMonth,
	statisticsEndDate,
	periodIncome,
	compoundReturn,
	loadBudgetMonths
} from './period.js';

const feb2027 = new Date(2027, 1, 15);

test('REQ-06 분기 이전 이동', () => {
	const p = shiftPeriod(2027, 1, 'quarter', -1);
	assert.equal(periodLabel(p.year, p.month, 'quarter'), '2026 4분기');
	const r = periodRange(p.year, p.month, 'quarter');
	assert.deepEqual([r.startDate, r.endDate], ['2026-10-01', '2026-12-31']);
});

test('단위별 이동 폭', () => {
	assert.deepEqual(shiftPeriod(2027, 1, 'month', -1), { year: 2026, month: 12 });
	assert.deepEqual(shiftPeriod(2027, 1, 'half', 1), { year: 2027, month: 7 });
	assert.deepEqual(shiftPeriod(2027, 1, 'year', 1), { year: 2028, month: 1 });
});

test('REQ-09/10 수익 가정', () => {
	const q1 = periodRange(2027, 1, 'quarter').months;
	assert.equal(periodIncome([], q1, feb2027), 6400000);
	assert.equal(periodIncome([], periodRange(2026, 10, 'quarter').months, feb2027), 9600000);
	assert.equal(periodIncome([], periodRange(2027, 4, 'quarter').months, feb2027), 9600000);
	const earn = [{ class_name: 'earn', date: '2027-01-25', cost: 1000 }];
	assert.equal(periodIncome(earn, q1, feb2027), 3201000);
});

test('REQ-11/12 주식 수익률 복리', () => {
	const months = periodRange(2027, 1, 'quarter').months;
	const stock = [
		{ month: '2027-01', return: 10 },
		{ month: '2027-02', return: -10 },
		{ month: '2027-03', return: null }
	];
	assert.equal(compoundReturn(stock, months).toFixed(2), '-1.00');
	assert.equal(compoundReturn([], months), null);
});

test('REQ-14 캘린더 달', () => {
	assert.deepEqual(calendarMonth(2026, 11, 'quarter', feb2027), { year: 2026, month: 12 });
	assert.deepEqual(calendarMonth(2027, 1, 'quarter', feb2027), { year: 2027, month: 2 });
});

test('REQ-18 통계 종료일', () => {
	assert.equal(statisticsEndDate(2026, 2, 'year', feb2027), '2026-12-31');
	assert.equal(statisticsEndDate(2027, 2, 'year', feb2027), '2027-02-15');
});

test('예산은 호출이 겹쳐도 한 번에 한 달씩 오름차순으로 조회한다', async () => {
	const calls = [];
	let active = 0;
	const fetch = async (year, month) => {
		assert.equal(++active, 1);
		await new Promise((r) => setTimeout(r, 1));
		active--;
		calls.push(`${year}-${month}`);
		return [month];
	};
	const [a, b] = await Promise.all([
		loadBudgetMonths([{ year: 2027, month: 2 }, { year: 2027, month: 1 }], fetch),
		loadBudgetMonths([{ year: 2027, month: 3 }], fetch)
	]);
	assert.deepEqual(calls, ['2027-1', '2027-2', '2027-3']);
	assert.deepEqual([a, b], [[1, 2], [3]]);
});

test('실패한 조회 뒤에도 다음 조회는 실행되고, 지난 요청은 건너뛴다', async () => {
	const months = [{ year: 2027, month: 1 }];
	await assert.rejects(loadBudgetMonths(months, async () => Promise.reject(new Error('x'))), /x/);
	assert.deepEqual(await loadBudgetMonths(months, async () => [1]), [1]);
	assert.deepEqual(await loadBudgetMonths(months, () => assert.fail('조회하면 안 됨'), () => true), []);
});
