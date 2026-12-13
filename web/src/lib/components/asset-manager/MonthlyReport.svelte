<script>
	import { getTransactions, getStockOverview } from '$lib/api/asset-manager.js';
	import { onMount } from 'svelte';
	import { CHART_COLORS } from '$lib/constants.js';
	import PieChart from './module/PieChart.svelte';
	import TransactionDropdown from './TransactionDropdown.svelte';
	import TransactionForm from './TransactionForm.svelte';
    import BudgetManager from './BudgetManager.svelte';
    import TransactionTypeIcon from '$lib/components/ui/TransactionTypeIcon.svelte';

    let { class: className = '', style = '' } = $props();

	let year = $state(new Date().getFullYear());
	let month = $state(new Date().getMonth() + 1);

	// 기본 수익 가정값 (수익이 0일 때 사용)
	let defaultIncome = $state(3200000);
	let transactions = $state([]);
	let loading = $state(true);
	let stockRate = $state(null); // 이번 달 주식 수익률(입출금 미반영). 실패 시 null → '-'
	onMount(() => {
		getStockOverview().then((d) => (stockRate = d.month_return)).catch(() => {});
	});
	let error = $state('');

	let selectedTierTransactions = $state([]);
	let isDropdownVisible = $state(false);
	let dropdownTitle = $state('');

	let isFormOpen = $state(false);
	let editTransaction = $state(null);
	// Sankey 비활성화: true로 바꾸면 탭 + 다이어그램 복구 (lazy import라 꺼져 있으면 모듈 로드 안 함)
	const SHOW_SANKEY = false;
	let slideIdx = $state(0);
	let slide0H = $state(0);
	let slide1H = $state(0);
	const containerH = $derived(slideIdx === 0 ? slide0H : slide1H);

	const circleRadius = 80; // 외부 원의 반지름

	function changeMonth(delta) {
		month += delta;
		if (month > 12) {
			month = 1;
			year += 1;
		} else if (month < 1) {
			month = 12;
			year -= 1;
		}
		loadStatistics();
	}

	function handleTierClick(tier) {
		selectedTierTransactions = transactions.filter(t => t.tier_name === tier.name);
		dropdownTitle = tier.display_name;
		isDropdownVisible = true;
	}

	function handleEditTransaction(transaction) {
		editTransaction = transaction;
		isFormOpen = true;
		isDropdownVisible = false;
	}

	async function handleFormSuccess() {
		await loadStatistics();
	}

	async function loadStatistics() {
		loading = true;
		error = '';
		try {
            // 해당 월의 시작일과 종료일 계산
            const startDate = new Date(year, month - 1, 1);
            const endDate = new Date(year, month, 0);
            
            const formatDate = (date) => {
                const y = date.getFullYear();
                const m = String(date.getMonth() + 1).padStart(2, '0');
                const d = String(date.getDate()).padStart(2, '0');
                return `${y}-${m}-${d}`;
            };

			transactions = await getTransactions({
                start_date: formatDate(startDate),
                end_date: formatDate(endDate),
                limit: 10000 // 충분히 큰 수
            });
		} catch (err) {
			error = '데이터를 불러오는 중 오류가 발생했습니다: ' + err.message;
		} finally {
			loading = false;
		}
	}

	function formatCurrency(value) {
		return new Intl.NumberFormat('ko-KR').format(value) + '원';
	}

	function getMaskedCurrency(value) {
		const formatted = new Intl.NumberFormat('ko-KR').format(Math.floor(Math.abs(value)));
		return formatted.replace(/[0-9]/g, '*') + '원';
	}

	// 차트 데이터 계산
	const chartData = $derived(() => {
		if (!transactions) return null;

        let earn_total = 0;
        let spend_total = 0;
        let save_total = 0;
        const spendByTier = {};

        // 트랜잭션 집계
        transactions.forEach(tx => {
            const cost = tx.cost;
            if (tx.class_name === 'earn') {
                earn_total += cost;
            } else if (tx.class_name === 'spend') {
                spend_total += cost;
                
                // 티어별 집계
                const tierName = tx.tier_name;
                const tierDisplayName = tx.tier_display_name || tierName;
                const categoryName = tx.category_display_name || tx.category_name;
                
                if (!spendByTier[tierName]) {
                    spendByTier[tierName] = {
                        name: tierName,
                        display_name: tierDisplayName,
                        total: 0,
                        categories: {}
                    };
                }
                spendByTier[tierName].total += cost;

                if (!spendByTier[tierName].categories[categoryName]) {
                    spendByTier[tierName].categories[categoryName] = 0;
                }
                spendByTier[tierName].categories[categoryName] += cost;
            } else if (tx.class_name === 'save') {
                save_total += cost;
            }
        });

		const income = earn_total > 0 ? earn_total : defaultIncome;
		const spend = spend_total;
		const save = save_total;
		const balance = earn_total - spend_total - save_total;

		const spendPercent = (spend / income) * 100;
		const savePercent = (save / income) * 100;
		const balancePercent = (balance / income) * 100;

        // 티어 배열로 변환 및 정렬 (금액 내림차순)
        const tiers = Object.values(spendByTier).sort((a, b) => b.total - a.total);

		// SVG 원형 차트를 위한 각도 계산 (시작점은 -90도, 즉 12시 방향)
		const circumference = 2 * Math.PI * circleRadius; // 외부 원의 둘레 (반지름 80)
        const labelRadius = circleRadius * 1.3; // 라벨 위치 반지름
        const cx = 120;
        const cy = 120;
        
        let currentRotation = -90;
        
        const tierSegments = tiers.map((tier, index) => {
            const percent = spend > 0 ? (tier.total / spend) * 100 : 0;
            const angleSize = (percent / 100) * 360;
            const dash = (percent / 100) * circumference;
            const rotation = currentRotation;
            
            // 라벨 위치 계산 (세그먼트의 중간 각도)
            const midAngleDeg = rotation + (angleSize / 2);
            const midAngleRad = (midAngleDeg * Math.PI) / 180;
            
            const labelX = cx + labelRadius * Math.cos(midAngleRad);
            const labelY = cy + labelRadius * Math.sin(midAngleRad);

            // 카테고리 정렬 (금액 내림차순)
            const categoryList = Object.entries(tier.categories)
                .map(([name, value]) => ({ name, value }))
                .sort((a, b) => b.value - a.value);

            currentRotation += angleSize;
            
            return {
                ...tier,
                percent: percent.toFixed(1),
                dash,
                rotation,
                color: CHART_COLORS[index % CHART_COLORS.length],
                labelX,
                labelY,
                categoryList
            };
        });

		return {
			income,
			spend,
			save,
			balance,
			spendPercent: spendPercent.toFixed(1),
			savePercent: savePercent.toFixed(1),
			balancePercent: balancePercent.toFixed(1),
            tierSegments,
			circumference,
			usingDefault: earn_total === 0
		};
	});

	$effect(() => {
		loadStatistics();
	});
</script>

<div class="module-container {className}" {style}>
	<div class="chart-header">
		<div class="month-nav">
			<button class="nav-btn" onclick={() => changeMonth(-1)} aria-label="이전 달">
				<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<polyline points="15 18 9 12 15 6"></polyline>
				</svg>
			</button>
			<h3>
				{year}-{month}
			</h3>
			<button class="nav-btn" onclick={() => changeMonth(1)} aria-label="다음 달">
				<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<polyline points="9 18 15 12 9 6"></polyline>
				</svg>
			</button>
		</div>
		<button class="refresh-btn" onclick={loadStatistics} disabled={loading} aria-label="새로고침">
			<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class:spinning={loading}>
				<polyline points="23 4 23 10 17 10"></polyline>
				<polyline points="1 20 1 14 7 14"></polyline>
				<path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path>
			</svg>
		</button>
	</div>

	{#if loading}
		<div class="loading">
			<div class="spinner"></div>
			<p>데이터를 불러오는 중...</p>
		</div>
	{:else if error}
		<div class="error">
			<p>{error}</p>
			<button class="retry-btn" onclick={loadStatistics}>다시 시도</button>
		</div>
	{:else if transactions && chartData()}
		<!-- 슬라이드 탭 -->
		<div class="slide-tabs">
			<button class="slide-tab" class:active={slideIdx === 0} onclick={() => (slideIdx = 0)}>
				pieChart
			</button>
			{#if SHOW_SANKEY}
			<button class="slide-tab" class:active={slideIdx === 1} onclick={() => (slideIdx = 1)}>
				Sankey	
			</button>
			{/if}
		</div>

		<!-- 슬라이드 컨테이너 -->
		<div class="slide-container" style={containerH ? `height:${containerH}px` : ''}>
			<div class="slide-track" style="left: {-slideIdx * 100}%">
				<!-- Slide 0: 파이차트 + 통계 테이블 -->
				<div class="slide" bind:clientHeight={slide0H}>
					<div class="circular-chart-container">
						<PieChart
							tierSegments={chartData().tierSegments}
							circumference={chartData().circumference}
							spend={chartData().spend}
							{circleRadius}
							onTierClick={handleTierClick}
						/>

						<!-- 범례 및 통계 테이블 -->
						<div class="table-container">
							<table class="data-table">
								<tbody>
									<tr class="row-earn">
										<td class="cell-label">
											<span class="cell-icon"><TransactionTypeIcon type="earn" /></span>
											<span>수익</span>
											{#if chartData().usingDefault}
												<span class="cell-badge">d</span>
											{/if}
										</td>
										<td class="cell-amount text-right">
											<span class="masked-container">
												<span class="masked-value">{getMaskedCurrency(chartData().income)}</span>
												<span class="real-value">{formatCurrency(chartData().income)}</span>
											</span>
										</td>
										<td class="text-center">
											<span class="cell-percent">100%</span>
										</td>
									</tr>

									<tr class="row-spend">
										<td class="cell-label">
											<span class="cell-icon"><TransactionTypeIcon type="spend" /></span>
											<span>지출</span>
										</td>
										<td class="cell-amount text-right">{formatCurrency(chartData().spend)}</td>
										<td class="text-center">
											<span class="cell-percent spend">{chartData().spendPercent}%</span>
										</td>
									</tr>

									<tr class="row-save">
										<td class="cell-label">
											<span class="cell-icon"><TransactionTypeIcon type="save" /></span>
											<span>저축</span>
										</td>
										<td class="cell-amount text-right">{formatCurrency(chartData().save)}</td>
										<td class="text-center">
											<span class="cell-percent save">{chartData().savePercent}%</span>
										</td>
									</tr>

									<tr class="{chartData().balance >= 0 ? 'row-positive' : 'row-negative'}">
										<td class="cell-label">
											<span class="cell-icon"><TransactionTypeIcon type={chartData().balance >= 0 ? 'earn' : 'spend'} /></span>
											<span>잔액</span>
										</td>
										<td class="cell-amount text-right">
											<span class="masked-container">
												<span class="masked-value"
													>{getMaskedCurrency(Math.abs(chartData().balance))}</span
												>
												<span class="real-value">{formatCurrency(Math.abs(chartData().balance))}</span>
											</span>
										</td>
										<td class="text-center">
											<span class="cell-percent balance">{chartData().balancePercent}%</span>
										</td>
									</tr>
									<tr>
										<td class="cell-label"><span>주식 수익률</span></td>
										<td class="cell-amount text-right">
											{stockRate == null ? '-' : (stockRate > 0 ? '+' : '') + stockRate.toFixed(2) + '%'}
										</td>
										<td></td>
									</tr>
								</tbody>
							</table>
						</div>
					</div>

					<BudgetManager
						{year}
						{month}
						bind:transactions
						style="border: transparent; padding: 0px;"
					/>
				</div>

				<!-- Slide 1: Sankey 다이어그램 -->
				{#if SHOW_SANKEY}
				<div class="slide" bind:clientHeight={slide1H}>
					{#await import('./SankeyDiagram.svelte') then { default: SankeyDiagram }}
						<SankeyDiagram {transactions} />
					{/await}
				</div>
				{/if}
			</div>
		</div>
	{/if}

	<TransactionDropdown 
		bind:visible={isDropdownVisible}
		transactions={selectedTierTransactions}
		mode="list"
		title={dropdownTitle}
		onEditTransaction={handleEditTransaction}
	/>
</div>

{#if isFormOpen}
    <TransactionForm 
        bind:isOpen={isFormOpen} 
        initialTransaction={editTransaction}
        onSuccess={handleFormSuccess} 
    />
{/if}

<style>
	/* === 슬라이드 === */
	.slide-tabs {
		display: flex;
		gap: 6px;
		margin-bottom: 16px;
	}

	.slide-tab {
		padding: 5px 14px;
		border: 1px solid var(--border-color);
		border-radius: var(--radius-md);
		background: transparent;
		color: var(--text-secondary);
		font-size: 0.85rem;
		cursor: pointer;
		transition: all 0.2s;
		font-family: Pretendard, sans-serif;
	}

	.slide-tab.active {
		border-color: var(--text-primary);
		color: var(--text-primary);
		background: var(--bg-secondary);
	}

	.slide-container {
		overflow: hidden;
		transition: height 0.4s cubic-bezier(0.4, 0, 0.2, 1);
	}

	.slide-track {
		display: flex;
		flex-wrap: nowrap;
		width: 200%;
		position: relative;
		transition: left 0.4s cubic-bezier(0.4, 0, 0.2, 1);
	}

	.slide {
		width: 50%;
		flex-shrink: 0;
		min-width: 0;
	}

	/* 동심원 차트 컨테이너 */
	.circular-chart-container {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 20px;
		align-items: center;
	}

    /* 행별 강조 색상 - 전역 스타일 오버라이드 */
	.cell-percent.spend {
		background: rgba(244, 67, 54, 0.1);
		color: var(--text-danger);
	}

	.cell-percent.save {
		background: rgba(33, 150, 243, 0.1);
		color: var(--text-info);
	}

	.cell-percent.balance {
		background: var(--bg-tertiary);
		color: var(--text-secondary);
	}


	/* Tablet/Mobile (< 768px) */
	@media (max-width: 768px) {
		.circular-chart-container {
			grid-template-columns: 1fr;
			gap: 20px;
		}
	}

    /* 마스킹 스타일 */
    .masked-container {
        cursor: pointer;
    }
    .masked-container .real-value { display: none; }
    .masked-container .masked-value { display: inline; }
    
    .masked-container:hover .real-value { display: inline; }
    .masked-container:hover .masked-value { display: none; }
</style>
