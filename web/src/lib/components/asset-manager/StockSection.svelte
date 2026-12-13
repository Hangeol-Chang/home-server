<script>
	import { onMount } from 'svelte';
	import { Chart, registerables } from 'chart.js';
	import { getStockOverview } from '$lib/api/asset-manager.js';
	import { getChartColor } from '$lib/constants.js';

	Chart.register(...registerables);

	let data = $state(null);
	let error = $state('');
	let lineCanvas = $state(null);
	let barCanvas = $state(null);
	let charts = [];
	let detail = $state(null);

	const won = (v) => (v == null ? '-' : new Intl.NumberFormat('ko-KR').format(Math.round(v)) + '원');
	const pct = (v) => (v == null ? '-' : (v > 0 ? '+' : '') + v.toFixed(2) + '%');

	onMount(() => {
		load();
		return () => charts.forEach((c) => c.destroy());
	});

	async function load() {
		try {
			data = await getStockOverview();
			setTimeout(draw, 0);
		} catch (e) {
			error = '주식 데이터를 불러오지 못했습니다: ' + e.message;
		}
	}

	function draw() {
		const months = data?.months ?? [];
		if (!months.length || !lineCanvas || !barCanvas) return;
		charts.forEach((c) => c.destroy());
		const labels = months.map((m) => m.month);

		const line = new Chart(lineCanvas, {
			type: 'line',
			data: { labels, datasets: [{ label: '잔고', data: months.map((m) => m.balance), borderColor: getChartColor(2), tension: 0.2 }] },
			options: { responsive: true, plugins: { legend: { display: false } } }
		});

		// 종목 순서 = 최초 등장 순 → 한 그래프 안에서 종목=같은 색
		const names = [...new Set(months.flatMap((m) => m.holdings.map((h) => h.name)))];
		const bar = new Chart(barCanvas, {
			type: 'bar',
			data: {
				labels,
				datasets: names.map((n, i) => ({
					label: n,
					backgroundColor: getChartColor(i),
					data: months.map((m) => m.holdings.find((h) => h.name === n)?.eval ?? 0)
				}))
			},
			options: {
				responsive: true,
				scales: { x: { stacked: true }, y: { stacked: true } },
				onClick: (_, els) => { if (els.length) detail = months[els[0].index]; }
			}
		});
		charts = [line, bar];
	}
</script>

{#if error}
	<p class="err">{error}</p>
{:else if data}
	<div class="nums">
		<div><span>전체 잔고</span><b>{won(data.balance)}</b></div>
		<div><span>전체 수익률</span><b>{pct(data.total_return)}</b></div>
		<div><span>이번 달 수익률</span><b>{pct(data.month_return)}</b></div>
	</div>
	<p class="note">수익률은 입출금을 반영하지 않습니다.</p>
	{#if data.months.length}
		<canvas bind:this={lineCanvas}></canvas>
		<canvas bind:this={barCanvas}></canvas>
		{#if detail}
			<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
			<div class="overlay" onclick={() => (detail = null)}>
				<div class="modal" onclick={(e) => e.stopPropagation()}>
					<h3>{detail.month}</h3>
					<p>잔고 <b>{won(detail.balance)}</b></p>
					{#if detail.holdings.length}
						<table>
							<tbody>
								{#each [...detail.holdings].sort((a, b) => b.eval - a.eval) as h}
									<tr>
										<td>{h.name}</td>
										<td class="r">{won(h.eval)}</td>
										<td class="r">{detail.balance ? ((h.eval / detail.balance) * 100).toFixed(1) : '-'}%</td>
									</tr>
								{/each}
							</tbody>
						</table>
					{:else}
						<p class="note">보유 종목 없음</p>
					{/if}
					<button onclick={() => (detail = null)}>닫기</button>
				</div>
			</div>
		{/if}
	{:else}
		<p class="note">아직 스냅샷이 없습니다.</p>
	{/if}
{/if}

<style>
	.nums { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.75rem; margin-bottom: 0.5rem; }
	.nums div { display: flex; flex-direction: column; gap: 0.25rem; }
	.nums span, .note { font-size: 0.85rem; opacity: 0.7; }
	.nums b { font-size: 1.2rem; }
	canvas { margin-top: 1rem; max-height: 320px; }
	.err { color: #e74c3c; }
	.overlay { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.5); display: flex; align-items: center; justify-content: center; z-index: 1000; }
	.modal { background: var(--bg-color, #fff); color: inherit; padding: 1rem 1.25rem; border-radius: 8px; min-width: 280px; max-width: 90vw; max-height: 80vh; overflow: auto; }
	.modal table { width: 100%; margin: 0.5rem 0; }
	.modal .r { text-align: right; }
</style>
