<script>
	import { onMount } from 'svelte';
	import '$lib/styles/module.css';
	import '$lib/styles/module-common.css';
	import SegmentedControl from '$lib/components/ui/SegmentedControl.svelte';
	import { getHoldings } from '$lib/api/invest.js';
	import { getChartColor } from '$lib/constants.js';

	const LABEL = { KR: '국내주식', US: '해외주식', PN: '연금저축', CMA: 'CMA', ISA: 'ISA', IRP: 'IRP' };
	const ORDER = ['KR', 'US', 'ISA', 'PN', 'IRP', 'CMA'];

	const num = (n) => Math.round(n ?? 0).toLocaleString('ko-KR');
	const won = (n) => num(n) + '원';
	// 해외 단가는 외화(USD)
	const price = (n, m) => (n == null ? '-' : m === 'US' ? '$' + n.toLocaleString('en-US', { maximumFractionDigits: 2 }) : num(n));
	const sign = (n) => (n > 0 ? '+' : '') + num(n);
	const pct = (a, b) => (b ? ((a / b) * 100).toFixed(1) + '%' : '-');
	const tone = (n) => (n > 0 ? 'up' : n < 0 ? 'down' : '');

	let accounts = $state([]);
	let loading = $state(true);
	let error = $state('');
	let filter = $state('ALL');
	let unlocked = $state(false); // 저장 안 함: 들어올 때마다 잠금

	onMount(async () => {
		try {
			const r = await getHoldings();
			accounts = r.accounts.sort((a, b) => ORDER.indexOf(a.market) - ORDER.indexOf(b.market));
		} catch (e) {
			error = '투자 데이터를 불러오지 못했습니다: ' + (e.message ?? e);
		} finally {
			loading = false;
		}
	});

	const total = $derived(accounts.reduce((s, a) => s + (a.total ?? 0), 0));
	const cash = $derived(accounts.reduce((s, a) => s + (a.cash ?? 0), 0));
	const pnl = $derived(accounts.reduce((s, a) => s + (a.pnl ?? 0), 0));
	const pchs = $derived(accounts.reduce((s, a) => s + (a.pchs ?? 0), 0));
	const shown = $derived(filter === 'ALL' ? accounts : accounts.filter((a) => a.market === filter));
	const options = $derived([
		{ value: 'ALL', label: '전체' },
		...accounts.map((a) => ({ value: a.market, label: LABEL[a.market] ?? a.market }))
	]);
</script>

<svelte:head>
	<title>투자 | Home Server</title>
</svelte:head>

{#snippet money(text)}<data class="m"><bdi>{text}</bdi></data>{/snippet}

<div class="invest" class:locked={!unlocked}>
	<header class="page-header">
		<h1>Invest</h1>
		<label class="unlock">
			<input type="checkbox" role="switch" bind:checked={unlocked} aria-label="잠금 해제" />
			<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" aria-hidden="true">
				<rect x="5" y="11" width="14" height="10" rx="2" />
				<path d={unlocked ? 'M8 11V7a4 4 0 0 1 8 0' : 'M8 11V7a4 4 0 0 1 8 0v4'} />
			</svg>
		</label>
	</header>

	{#if loading}
		<div class="loading"><div class="spinner"></div><p>불러오는 중...</p></div>
	{:else if error}
		<div class="error"><p>{error}</p></div>
	{:else if !accounts.length}
		<div class="empty-state"><p>아직 스냅샷이 없습니다.</p></div>
	{:else}
		<section class="kpis">
			<div class="kpi main"><span>총 평가금액</span><b>{@render money(won(total))}</b></div>
			<div class="kpi"><span>평가손익</span><b class={tone(pnl)}>{@render money(sign(pnl) + '원')}</b>
				<small class={tone(pnl)}>{#if pchs}{@render money(((pnl / pchs) * 100).toFixed(2) + '%')}{/if}</small></div>
			<div class="kpi"><span>예수금</span><b>{@render money(won(cash))}</b><small>{@render money(pct(cash, total))}</small></div>
		</section>

		<section class="alloc">
			<div class="bar">
				{#each accounts as a, i}
					{#if a.total > 0}
						<div style="width:{(a.total / total) * 100}%; background:{getChartColor(i)}"
							title="{LABEL[a.market] ?? a.market}{unlocked ? ' ' + pct(a.total, total) : ''}"></div>
					{/if}
				{/each}
			</div>
		</section>

		<section class="cards">
			{#each accounts as a, i}
				<button type="button" class="acard" class:on={filter === a.market}
					onclick={() => (filter = filter === a.market ? 'ALL' : a.market)}>
					<span class="t"><i style="background:{getChartColor(i)}"></i>{LABEL[a.market] ?? a.market}
						<em>{@render money(pct(a.total, total))}</em></span>
					<small>{a.number ?? ''}</small>
					<b>{@render money(won(a.total))}</b>
					<small>
						{#if a.pnl}<span class={tone(a.pnl)}>{@render money(sign(a.pnl) + '원')}</span> · {/if}종목 {a.holdings.length}개{#if a.cash} · 예수금 {@render money(num(a.cash))}{/if}
					</small>
				</button>
			{/each}
		</section>

		<div class="filter"><SegmentedControl {options} bind:value={filter} aria-label="계좌 필터" /></div>

		{#each shown as a (a.market)}
			<section class="acct">
				<div class="acct-head">
					<h2>{LABEL[a.market] ?? a.market} <small class="no">{a.number ?? ''}</small></h2>
					<div class="acct-sum">
						<b>{@render money(won(a.total))}</b>
						{#if a.pnl}<span class={tone(a.pnl)}>{@render money(sign(a.pnl) + '원')}</span>{/if}
					</div>
				</div>
				{#if a.cash}<p class="cash">예수금 {@render money(won(a.cash))}</p>{/if}

				{#if a.holdings.length}
					<div class="scroll"><table>
						<thead><tr><th>종목</th><th>수량</th><th>평단가</th><th>현재가</th><th>수익률</th><th>평가금액</th><th>비중</th></tr></thead>
						<tbody>
							{#each a.holdings as h}
								<tr>
									<td class="name">{h.name}<small>{h.symbol}</small></td>
									<td>{num(h.qty)}</td>
									<td class={h.avg && h.price ? tone(h.price - h.avg) : ''}>{@render money(price(h.avg, a.market))}</td>
									<td>{@render money(price(h.price, a.market))}</td>
									<td class={tone(h.rate)}>{@render money(h.rate == null ? '-' : (h.rate > 0 ? '+' : '') + h.rate.toFixed(2) + '%')}</td>
									<td>{@render money(num(h.eval))}</td>
									<td class="w"><span style="width:{Math.min(100, (h.eval / (a.total || 1)) * 100)}%"></span>{@render money(pct(h.eval, a.total))}</td>
								</tr>
							{/each}
						</tbody>
					</table></div>
				{:else}
					<p class="none">보유 종목 없음</p>
				{/if}
			</section>
		{/each}
	{/if}
</div>

<style>
	.invest { max-width: 900px; margin: 0 auto; padding: 0 16px 40px; }
	.up { color: var(--danger); }   /* 국내 관행: 상승=빨강 */
	.down { color: #4a6fa5; }

	.invest .page-header { flex-direction: row; justify-content: space-between; align-items: center; }
	.unlock { position: relative; display: flex; cursor: pointer; }
	.unlock input { appearance: none; position: relative; width: 48px; height: 26px; margin: 0; border-radius: 13px; background: var(--line); cursor: pointer; transition: background 0.2s; }
	.unlock input::before { content: ''; position: absolute; top: 2px; left: 2px; width: 22px; height: 22px; border-radius: 50%; background: var(--surface); transition: transform 0.2s; }
	.unlock input:checked { background: var(--primary); }
	.unlock input:checked::before { transform: translateX(22px); }
	.unlock svg { position: absolute; top: 6px; left: 6px; width: 14px; height: 14px; color: var(--text-secondary); pointer-events: none; transition: transform 0.2s; }
	.unlock input:checked + svg { transform: translateX(22px); }

	/* 잠금: 값은 자리를 유지한 채 숨김. 감싸는 카드/셀에 hover하면 그 안의 값이 모두 보임 */
	.m { position: relative; display: inline-block; }
	.m bdi { white-space: nowrap; }
	.locked :is(.kpi, .acard, td, .acct-head, .cash):not(:hover) .m bdi { visibility: hidden; }
	.locked :is(.kpi, .acard, td, .acct-head, .cash):not(:hover) .m::after { content: '***'; position: absolute; left: 0; top: 0; }
	.locked :is(td, .acct-sum, .acard em) .m::after { left: auto !important; right: 0; }
	.locked td.w:not(:hover) span { display: none; } /* 비중 막대도 퍼센트 */

	.kpis { display: grid; grid-template-columns: 2fr 1fr 1fr; gap: 12px; margin-bottom: 20px; }
	.kpi { display: flex; flex-direction: column; gap: 4px; padding: 14px 16px; background: var(--primary-weak); border-radius: var(--radius-md); }
	.kpi span { font-size: 0.8rem; color: var(--text-tertiary); }
	.kpi b { font-size: 1.15rem; font-weight: 500; color: var(--text-primary); }
	.kpi.main b { font-size: 1.6rem; }
	.kpi small { font-size: 0.8rem; color: var(--text-tertiary); }
	.kpi small.up { color: var(--danger); } .kpi small.down { color: #4a6fa5; }
	.kpi b.up { color: var(--danger); } .kpi b.down { color: #4a6fa5; }

	.bar { display: flex; height: 10px; border-radius: var(--radius-md); overflow: hidden; background: var(--line); }
	.bar div { min-width: 2px; }
	.alloc { margin-bottom: 12px; }
	.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; margin-bottom: 20px; }
	.acard { display: flex; flex-direction: column; gap: 4px; text-align: left; padding: 12px 14px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); cursor: pointer; font: inherit; color: inherit; }
	.acard:hover, .acard.on { border-color: var(--ink-muted); background: var(--primary-weak); }
	.acard .t { display: flex; align-items: center; gap: 6px; font-size: 0.85rem; color: var(--text-secondary); }
	.acard .t i { width: 10px; height: 10px; border-radius: 2px; }
	.acard .t em { margin-left: auto; font-style: normal; color: var(--text-tertiary); }
	.acard b { font-size: 1.05rem; font-weight: 500; }
	.acard small { font-size: 0.75rem; color: var(--text-tertiary); }

	.filter { margin-bottom: 8px; overflow-x: auto; }

	.acct { border-top: 1px solid var(--line); padding: 16px 0; }
	.acct-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
	.acct-head h2 { margin: 0; font-size: 1.05rem; font-weight: 500; color: var(--text-primary); }
	.acct-sum { display: flex; flex-direction: column; align-items: flex-end; font-size: 0.85rem; }
	.acct-sum b { font-size: 1.05rem; font-weight: 500; }
	.scroll { overflow-x: auto; }
	td { white-space: nowrap; }
	td.up { color: var(--danger); } td.down { color: #4a6fa5; }
	.no { font-size: 0.8rem; font-weight: 300; color: var(--text-tertiary); }
	.cash, .none { margin: 6px 0 0; font-size: 0.85rem; color: var(--text-tertiary); }

	table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 0.9rem; font-variant-numeric: tabular-nums; }
	th { font-weight: 400; font-size: 0.78rem; color: var(--text-tertiary); text-align: right; padding: 6px 8px; border-bottom: 1px solid var(--line); }
	td { text-align: right; padding: 9px 8px; border-bottom: 1px solid var(--primary-weak); }
	th:first-child, td.name { text-align: left; }
	td.name small { display: block; font-size: 0.72rem; color: var(--text-tertiary); }
	td.w { position: relative; width: 80px; white-space: nowrap; }
	td.w span { position: absolute; left: 0; bottom: 0; height: 2px; background: var(--primary); }
	tbody tr:hover { background: var(--primary-weak); }

	@media (max-width: 600px) {
		.kpis { grid-template-columns: 1fr 1fr; }
		.kpi.main { grid-column: 1 / -1; }
		td, th { padding: 8px 4px; }
		td.w { width: 56px; }
	}
</style>
