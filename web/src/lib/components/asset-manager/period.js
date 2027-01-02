// 자산관리 페이지의 기간 계산. unit: month | quarter | half | year
const STEP = { month: 1, quarter: 3, half: 6, year: 12 };
export const DEFAULT_INCOME = 3200000; // 수익이 0인 달의 가정값

const pad = (v) => String(v).padStart(2, '0');
const index = (year, month) => year * 12 + month - 1;
const fromIndex = (i) => ({ year: Math.floor(i / 12), month: (i % 12) + 1 });
const todayString = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export function periodRange(year, month, unit) {
	const n = STEP[unit];
	const first = Math.floor((month - 1) / n) * n + 1;
	const months = Array.from({ length: n }, (_, i) => ({ year, month: first + i }));
	const last = first + n - 1;
	return {
		months,
		startDate: `${year}-${pad(first)}-01`,
		endDate: `${year}-${pad(last)}-${new Date(year, last, 0).getDate()}`
	};
}

export function shiftPeriod(year, month, unit, dir) {
	return fromIndex(index(year, month) + dir * STEP[unit]);
}

export function periodLabel(year, month, unit) {
	if (unit === 'quarter') return `${year} ${Math.ceil(month / 3)}분기`;
	if (unit === 'half') return `${year} ${month <= 6 ? '상반기' : '하반기'}`;
	if (unit === 'year') return `${year}`;
	return `${year}-${pad(month)}`;
}

const containsToday = ({ startDate, endDate }, today) => {
	const t = todayString(today);
	return startDate <= t && t <= endDate;
};

// 캘린더에 보여줄 달: 진행 중인 기간이면 이번 달, 아니면 기간의 마지막 달
export function calendarMonth(year, month, unit, today = new Date()) {
	const range = periodRange(year, month, unit);
	if (containsToday(range, today)) return { year, month: today.getMonth() + 1 };
	return range.months.at(-1);
}

export function statisticsEndDate(year, month, unit, today = new Date()) {
	const range = periodRange(year, month, unit);
	return containsToday(range, today) ? todayString(today) : range.endDate;
}

// 월별로 수익이 0이면 가정값을 더한다. 진행 중인 기간의 이번 달 이후 달은 제외.
export function periodIncome(transactions, months, today = new Date()) {
	const now = index(today.getFullYear(), today.getMonth() + 1);
	const inProgress = months.some((m) => index(m.year, m.month) === now);
	return months.reduce((total, { year, month }) => {
		const prefix = `${year}-${pad(month)}`;
		const earn = transactions
			.filter((t) => t.class_name === 'earn' && t.date.startsWith(prefix))
			.reduce((sum, t) => sum + t.cost, 0);
		if (earn > 0) return total + earn;
		return inProgress && index(year, month) > now ? total : total + DEFAULT_INCOME;
	}, 0);
}

// stockMonths: [{ month: 'YYYY-MM', return: % }]. 값이 하나도 없으면 null
export function compoundReturn(stockMonths, months) {
	const values = months
		.map(({ year, month }) => stockMonths.find((s) => s.month === `${year}-${pad(month)}`)?.return)
		.filter((v) => v != null);
	if (!values.length) return null;
	return (values.reduce((acc, v) => acc * (1 + v / 100), 1) - 1) * 100;
}

// /budgets는 없는 행을 만들고 전월에서 이월하므로, 이 로더를 거치는 조회는 한 번에 한 달씩 오름차순으로 한다.
// (BudgetEditor처럼 getBudgets를 직접 부르는 곳은 여기에 포함되지 않는다.)
let queue = Promise.resolve();

export function loadBudgetMonths(months, getBudgets, isStale = () => false) {
	const ordered = [...months].sort((a, b) => index(a.year, a.month) - index(b.year, b.month));
	const run = queue.then(async () => {
		const budgets = [];
		for (const { year, month } of ordered) {
			if (isStale()) break;
			budgets.push(...(await getBudgets(year, month)));
		}
		return budgets;
	});
	queue = run.catch(() => {});
	return run;
}
