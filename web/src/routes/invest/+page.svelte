<script>
	import { onMount } from 'svelte';
	import '$lib/styles/module.css';
	import '$lib/styles/module-common.css';
	import { getHoldings } from '$lib/api/invest.js';

	const LABEL = { KR: '국내(위탁)', US: '해외(위탁)', PN: '연금저축', CMA: 'CMA', ISA: 'ISA', IRP: 'IRP' };
	const won = (n) => Math.round(n ?? 0).toLocaleString('ko-KR');

	let accounts = $state([]);
	let error = $state('');
	onMount(async () => {
		try {
			accounts = (await getHoldings()).accounts;
		} catch (e) {
			error = e.message ?? String(e);
		}
	});
	let sum = $derived(accounts.reduce((a, x) => a + (x.total ?? 0), 0));
</script>

<svelte:head>
	<title>투자 | Home Server</title>
</svelte:head>

<div class="test-page-container">
	<header class="page-header">
		<h1>투자</h1>
		<p class="subtitle">잔고 / 보유 현황 (임시) · 합계 {won(sum)}원</p>
	</header>

	{#if error}<p>{error}</p>{/if}

	{#each accounts as a}
		<section class="acct">
			<h3>{LABEL[a.market] ?? a.market} <small>{a.date}</small></h3>
			<p>평가 {won(a.total)}원 · 예수금 {won(a.cash)}원 · 손익 {won(a.pnl)}원</p>
			{#if a.holdings.length}
				<table>
					<thead><tr><th>종목</th><th>수량</th><th>평가금액</th></tr></thead>
					<tbody>
						{#each a.holdings as h}
							<tr><td>{h.name} <small>{h.symbol}</small></td><td>{h.qty}</td><td>{won(h.eval)}</td></tr>
						{/each}
					</tbody>
				</table>
			{:else}
				<p><small>보유 종목 없음</small></p>
			{/if}
		</section>
	{/each}
</div>

<style>
	.acct { margin: 1rem 0; }
	table { width: 100%; border-collapse: collapse; }
	th, td { padding: 4px 8px; border-bottom: 1px solid #8884; text-align: right; }
	th:first-child, td:first-child { text-align: left; }
</style>
