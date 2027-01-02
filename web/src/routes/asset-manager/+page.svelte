<script>
	import SegmentedControl from '$lib/components/ui/SegmentedControl.svelte';
	import TransactionForm from '$lib/components/asset-manager/TransactionForm.svelte';
	import LLMReportGenerator from '$lib/components/asset-manager/LLMReportGenerator.svelte';
	import MonthlyReport from '$lib/components/asset-manager/MonthlyReport.svelte';
	import TransactionList from '$lib/components/asset-manager/TransactionList.svelte';
	import CalendarView from '$lib/components/asset-manager/CalendarView.svelte';
	import PeriodComparison from '$lib/components/asset-manager/PeriodComparison.svelte';
	import StockSection from '$lib/components/asset-manager/StockSection.svelte';
	import YearlyIncomeChart from '$lib/components/asset-manager/YearlyIncomeChart.svelte';
	import { getTransactions } from '$lib/api/asset-manager.js';
	import { device } from '$lib/stores/device';
	import BudgetComparisonChart from '$lib/components/asset-manager/BudgetComparisonChart.svelte';
	import BudgetEditor from '$lib/components/asset-manager/BudgetEditor.svelte';
	import RecurringPaymentManager from '$lib/components/asset-manager/RecurringPaymentManager.svelte';
	import {
		periodRange,
		shiftPeriod,
		periodLabel,
		calendarMonth,
		statisticsEndDate
	} from '$lib/components/asset-manager/period.js';
	import '$lib/styles/module.css';
	import '$lib/styles/module-common.css';

	// 상태 관리
	let isFormOpen = $state(false);
	let editTransaction = $state(null);
	let transactions = $state([]);
	let loading = $state(true);
	let error = $state('');

	// 필터
	let selectedClass = $state(null); // null=전체, 1=지출, 2=수익, 3=저축

	// 상단 교체기의 기간 (저장하지 않음)
	let periodYear = $state(new Date().getFullYear());
	let periodMonth = $state(new Date().getMonth() + 1);
	let periodUnit = $state('month'); // month | quarter | half | year
	const UNITS = [
		{ value: 'month', label: '월별' },
		{ value: 'quarter', label: '분기별' },
		{ value: 'half', label: '반기별' },
		{ value: 'year', label: '년별' }
	];

	function changePeriod(dir) {
		({ year: periodYear, month: periodMonth } = shiftPeriod(periodYear, periodMonth, periodUnit, dir));
	}

	const period = $derived({ year: periodYear, month: periodMonth, unit: periodUnit });
	const range = $derived(periodRange(periodYear, periodMonth, periodUnit));
	const calendar = $derived(calendarMonth(periodYear, periodMonth, periodUnit));
	const statsEndDate = $derived(statisticsEndDate(periodYear, periodMonth, periodUnit));

	let loadSeq = 0;

	async function loadTransactions() {
		const seq = ++loadSeq;
		loading = true;
		error = '';
		try {
			const filters = {
				start_date: range.startDate,
				end_date: range.endDate,
				limit: 10000 // ponytail: API 최대값. 한 기간이 이를 넘으면 페이지네이션 필요
			};
			if (selectedClass) {
				filters.class_id = selectedClass;
			}
			const data = await getTransactions(filters);
			if (seq === loadSeq) transactions = data;
		} catch (err) {
			if (seq === loadSeq) error = '거래 내역을 불러오는데 실패했습니다: ' + err.message;
		} finally {
			if (seq === loadSeq) loading = false;
		}
	}

	function handleEditTransaction(transaction) {
		editTransaction = transaction;
		isFormOpen = true;
	}

	async function handleTransactionSuccess() {
		await loadTransactions();
	}

	// 필터 변경 시 자동 로드
	$effect(() => {
		loadTransactions();
	});
</script>

<svelte:head>
	<title>[HS] Asset Manager</title>
</svelte:head>

<div class="asset-manager-page" class:mobile={$device.isMobile} class:tablet={$device.isTablet}>
	<!-- 헤더 -->
	<header class="page-header">
		<h1>Asset Manager</h1>
		<div class="header-actions">
			<a href="/asset-manager/admin" class="admin-link">
				<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<circle cx="12" cy="12" r="3"></circle>
					<path d="M12 1v6m0 6v6"></path>
					<path d="M1 12h6m6 0h6"></path>
				</svg>
				관리
			</a>
			<button
				class="add-btn"
				onclick={() => { editTransaction = null; isFormOpen = true; }}
			>
				<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<line x1="12" y1="5" x2="12" y2="19" />
					<line x1="5" y1="12" x2="19" y2="12" />
				</svg>
				거래 등록
			</button>
		</div>
	</header>

	<!-- 기간 교체기 (상단 고정) -->
	<div class="period-bar">
		<div class="month-nav">
			<button class="nav-btn" onclick={() => changePeriod(-1)} aria-label="이전">
				<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<polyline points="15 18 9 12 15 6"></polyline>
				</svg>
			</button>
			<h3>{periodLabel(periodYear, periodMonth, periodUnit)}</h3>
			<button class="nav-btn" onclick={() => changePeriod(1)} aria-label="다음">
				<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<polyline points="9 18 15 12 9 6"></polyline>
				</svg>
			</button>
		</div>
		<SegmentedControl options={UNITS} bind:value={periodUnit} aria-label="기간 단위" />
	</div>

	<!-- 거래 등록 폼 -->
	<TransactionForm bind:isOpen={isFormOpen} initialTransaction={editTransaction} onSuccess={handleTransactionSuccess} />

	<!-- AI 재무 리포트 생성 -->
	<LLMReportGenerator />

	<!-- 월간 리포트 -->
	<MonthlyReport {period} />

	<hr>
	<button class="part-btn">
		월간 캘린더
	</button>
	<hr>

	<!-- 월간 캘린더 뷰 -->
	<CalendarView year={calendar.year} month={calendar.month} />

	<hr>
	<div class="part-header">
		<button class="part-btn">
			예산 관리
		</button>
	</div>
	<hr>

	<!-- 예산 대비 지출 차트 -->
	<BudgetComparisonChart year={periodYear} month={periodMonth} period={periodUnit} />

	<!-- 예산 수정은 월 단위 -->
	{#if periodUnit === 'month'}
		<BudgetEditor year={periodYear} month={periodMonth} />
	{/if}

	<hr>
	<button class="part-btn">
		월별 수익 비교
	</button>
	<hr>

	<!-- 월별 수익 비교 차트 -->
	<YearlyIncomeChart year={periodYear} />

	<hr>
	<button class="part-btn">
		주식
	</button>
	<hr>

	<StockSection />

	<hr>
	<button class="part-btn">
		기간별 통계
	</button>
	<hr>

	<!-- 기간별 비교 분석 -->
	<PeriodComparison unit="week" periods={4} endDate={statsEndDate} />
	<hr>
	<button class="part-btn">
		정기 결제
	</button>
	<hr>

	<RecurringPaymentManager />

	<!-- 거래 내역 리스트 -->
	<TransactionList
		{transactions}
		{loading}
		{error}
		onReload={loadTransactions}
		onOpenForm={() => { editTransaction = null; isFormOpen = true; }}
		onEditTransaction={handleEditTransaction}
	/>
</div>

<style>
	/* 왼쪽 정렬 한 줄 pill. 배경은 내용 너비만큼만 칠한다 */
	.period-bar {
		position: sticky;
		top: 8px;
		z-index: 110; /* 예산 툴팁(100)·표 머리글(10)보다 위, 드롭다운·모달(998+)보다 아래 */
		display: flex;
		align-items: center;
		gap: 8px;
		width: fit-content;
		max-width: 100%;
		padding: 4px 4px 4px 6px;
		background: var(--bg-primary);
		border: 1px solid var(--border-color);
		border-radius: 999px;
	}

	.period-bar .month-nav {
		gap: 2px;
	}

	.period-bar h3 {
		margin: 0;
		min-width: 84px;
		font-size: 0.95rem;
		text-align: center;
		white-space: nowrap;
	}

	.period-bar .nav-btn {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 30px;
		height: 36px;
		padding: 0;
		border-radius: 999px;
	}

	.period-bar :global(.segmented) {
		border-radius: 999px;
	}

	.period-bar :global(.segmented button) {
		min-height: 36px;
		padding: 0 7px;
		font-size: 0.8rem;
	}

	.asset-manager-page {
		max-width: 1200px;
		margin: 0 auto;
		padding: 12px;
	}

	.part-btn {
		text-decoration: none;
		width: 100%;
		background-color: var(--bg-primary);
		border: transparent;
		border-radius: var(--radius-md);
		padding: 8px;
		margin: 8px 0;
		text-align: left;
		font-size: 1.3rem;
		font-weight: 400;
		color: var(--text-primary);
		cursor: pointer;
		transition: all 0.3s;

		background: linear-gradient(to right, 
			var(--bg-secondary) 0%, var(--bg-secondary) 49%, 
			var(--bg-primary) 50%, var(--bg-primary) 100%
		);
		background-size: 200% 100%;
		background-position: right center;

		&:hover {
			background-position: left center;
			transform: translateY(-2px);
		}
	}

	/* Tablet/Mobile (< 768px) */
	.asset-manager-page {
		&.tablet {
			padding: 16px;

			.part-btn {
				font-size: 1.1rem;
				padding: 6px;
			}
		}

		/* Mobile (< 320px) */
		&.mobile {
			padding: 8px;

			.part-btn {
				font-size: 1rem;
				padding: 6px;
			}
		}
	}
</style>
