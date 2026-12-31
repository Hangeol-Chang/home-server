<script>
	import { onMount } from 'svelte';
	import { getBankBalances, setBankBalance } from '$lib/api/asset-manager.js';

	let accounts = $state([]);
	let error = $state('');

	async function load() {
		try {
			accounts = await getBankBalances();
			error = '';
		} catch (e) {
			error = '계좌 잔액을 불러오지 못했습니다: ' + e.message;
		}
	}

	async function edit({ account, balance }) {
		const input = prompt(`(${account}) 현재 잔액`, balance);
		if (input === null) return;
		const value = input.replace(/[,원\s]/g, '');
		if (!/^-?\d+$/.test(value)) return alert('숫자만 입력해주세요');
		try {
			await setBankBalance(account, Number(value));
			await load();
		} catch (e) {
			error = '잔액 저장 실패: ' + e.message;
		}
	}

	onMount(load);
</script>

{#if error}<p>{error}</p>{/if}
{#each accounts as a}
	<p>계좌({a.account}) 잔액 <b>{a.balance.toLocaleString('ko-KR')}원</b> <button onclick={() => edit(a)}>수정</button></p>
{/each}
