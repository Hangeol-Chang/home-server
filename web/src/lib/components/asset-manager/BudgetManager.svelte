<script>
    import { getBudgets, getCategories, getSubCategories } from '$lib/api/asset-manager.js';
    import TransactionDropdown from './TransactionDropdown.svelte';
    import TransactionForm from './TransactionForm.svelte';
    import BudgetEditor from './BudgetEditor.svelte';
    import { onMount, onDestroy } from 'svelte';
    import { loadBudgetMonths } from './period.js';
    import { getChartColor } from '$lib/constants.js';

    
    let { 
        months, transactions = $bindable([]),
        class: className = '', style = ''
    } = $props();

    let categories = $state([]);
    let budgets = $state([]);

    let allSubCategories = $state([]); // 모든 하위 카테고리 (툴팁용)

    // Transaction Dropdown State
    let showTransactionDropdown = $state(false);
    let transactionDropdownTitle = $state('');
    let transactionDropdownList = $state([]);

    // Transaction Form State
    let isFormOpen = $state(false);
    let editTransaction = $state(null);

    function openTransactionDropdown(categoryName, categoryId) {
        transactionDropdownTitle = `${categoryName} 지출 내역`;
        transactionDropdownList = transactions.filter(t => t.category_id === categoryId);
        showTransactionDropdown = true;
    }

    function handleEditTransaction(transaction) {
        editTransaction = transaction;
        isFormOpen = true;
        showTransactionDropdown = false;
    }

    async function handleTransactionSuccess() {
        // transactions는 부모(MonthlyReport)가 관리 - 부모에서 자동 갱신됨
    }

    // 지출 예산 분포 계산
    let budgetDistribution = $derived.by(() => {
        // 지출 카테고리 ID 목록
        const spendCategoryIds = new Set(categories.filter(c => c.class_id === 1).map(c => c.id));
        
        // 지출 예산만 필터링 (0원 초과)
        const spendBudgets = budgets.filter(b => spendCategoryIds.has(b.category_id) && b.budget_amount > 0);
        
        const totalSpend = spendBudgets.reduce((sum, b) => sum + b.budget_amount, 0);
        
        if (totalSpend === 0) return { total: 0, items: [] };

        const items = spendBudgets.map((b, index) => {
            const cat = categories.find(c => c.id === b.category_id);
            // 해당 카테고리의 하위 카테고리 찾기
            const subs = allSubCategories.filter(s => s.category_id === b.category_id).map(s => s.name);
            
            // 실제 지출액 계산
            const actualSpend = (transactions || [])
                .filter(t => t.category_id === b.category_id)
                .reduce((sum, t) => sum + t.cost, 0);

            return {
                categoryId: b.category_id,
                name: cat ? (cat.display_name || cat.name) : 'Unknown',
                amount: b.budget_amount,
                actualSpend: actualSpend,
                percentage: (b.budget_amount / totalSpend) * 100,
                color: getChartColor(index),
                subCategories: subs
            };
        }).sort((a, b) => b.amount - a.amount); // 금액 큰 순서대로 정렬

        return { 
            total: totalSpend, 
            items 
        };
    });

    onMount(async () => {
        try {
            [categories, allSubCategories] = await Promise.all([getCategories(), getSubCategories()]);
        } catch (err) {
            console.error('Failed to load budget data:', err);
        }
    });

    let loadSeq = 0;
    onDestroy(() => loadSeq++);

    // 기간이 바뀌면 예산 데이터 다시 로드
    $effect(() => {
        loadBudgets(months);
    });

    async function loadBudgets(list) {
        const seq = ++loadSeq;
        budgets = [];
        try {
            const rows = await loadBudgetMonths(list, getBudgets, () => seq !== loadSeq);
            if (seq !== loadSeq) return;
            // 카테고리별로 월 예산 합산
            const byCategory = new Map();
            for (const b of rows) {
                const sum = byCategory.get(b.category_id)?.budget_amount ?? 0;
                byCategory.set(b.category_id, { category_id: b.category_id, budget_amount: sum + b.budget_amount });
            }
            budgets = [...byCategory.values()];
        } catch (err) {
            console.error('Failed to load budgets:', err);
        }
    }

    function formatCurrency(value) {
        return new Intl.NumberFormat('ko-KR').format(value) + '원';
    }
</script>

<div class="module-container {className}" style={style}>
    <!-- 예산 분포 바 -->
    {#if budgetDistribution.total > 0}
        <div class="budget-distribution">
            <div class="distribution-header">
                <span class="label">예산별 분석</span>
                <div class="amount-info">
                    <span class="total-amount">{formatCurrency(budgetDistribution.total)}</span>
                </div>
            </div>
            <div class="progress-bar">
                {#each budgetDistribution.items as item}
                    <div 
                        class="progress-segment" 
                        style="width: {item.percentage}%; background-color: color-mix(in srgb, {item.color}, var(--line) 60%);"
                    >
                        {#if item.percentage > 5}
                            <span class="segment-label">{item.name} {item.percentage.toFixed(0)}%</span>
                        {/if}
                        
                        <!-- Custom Tooltip -->
                        <div class="custom-tooltip">
                            <div class="tooltip-header">
                                <span class="tooltip-name">{item.name}</span>
                                <span class="tooltip-amount">{formatCurrency(item.amount)}</span>
                            </div>
                            <div class="tooltip-percent">
                                전체의 {item.percentage.toFixed(1)}%
                            </div>
                            {#if item.subCategories && item.subCategories.length > 0}
                                <div class="tooltip-subs">
                                    <div class="subs-label">하위 항목:</div>
                                    <div class="subs-list">
                                        {item.subCategories.join(', ')}
                                    </div>
                                </div>
                            {/if}
                        </div>
                    </div>
                {/each}
            </div>

            <!-- 실제 지출 분포 바 -->
            <div class="progress-bar" style="margin-top: 8px;">
                {#each budgetDistribution.items as item}
                    <div 
                        class="progress-segment" 
                        style="width: {item.percentage}%; background-color: transparent; overflow: hidden; justify-content: flex-start;"
                        onclick={() => openTransactionDropdown(item.name, item.categoryId)}
                        role="button"
                        tabindex="0"
                        onkeydown={(e) => e.key === 'Enter' && openTransactionDropdown(item.name, item.categoryId)}
                    >
                        <div 
                            style="
                                width: {Math.min((item.actualSpend / item.amount) * 100, 100)}%; 
                                height: 100%; 
                                background-color: {item.color};
                            "
                        ></div>

                        {#if item.actualSpend > item.amount}
                            <div 
                                style="
                                    position: absolute;
                                    bottom: 0;
                                    left: 0;
                                    width: 100%;
                                    height: 4px;
                                    background-color: var(--danger);
                                "
                            ></div>
                        {/if}

                        {#if item.percentage > 5}
                            <span class="segment-label" style="position: absolute; left: 50%; transform: translateX(-50%); z-index: 1;">
                                {(item.actualSpend / budgetDistribution.total * 100).toFixed(1)}%
                            </span>
                        {/if}

                        <!-- Custom Tooltip -->
                        <div class="custom-tooltip">
                            <div class="tooltip-header">
                                <span class="tooltip-name">{item.name} (실제 지출)</span>
                                <span class="tooltip-amount">{formatCurrency(item.actualSpend)}</span>
                            </div>
                            <div class="tooltip-percent">
                                예산 대비 {(item.actualSpend / item.amount * 100).toFixed(1)}%
                            </div>
                        </div>
                    </div>
                {/each}
            </div>
        </div>
    {/if}
</div>

<TransactionDropdown 
    bind:visible={showTransactionDropdown}
    mode="list"
    title={transactionDropdownTitle}
    transactions={transactionDropdownList}
    onEditTransaction={handleEditTransaction}
/>

{#if isFormOpen}
    <TransactionForm 
        bind:isOpen={isFormOpen} 
        initialTransaction={editTransaction}
        onSuccess={handleTransactionSuccess} 
    />
{/if}

<style>
    .module-container {
        padding: 12px 0;
    }

    /* Budget Distribution Bar */
    .budget-distribution {
        margin-bottom: 4px;
        padding: 12px;
    }

    .distribution-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 12px;
    }

    .distribution-header .label {
        font-size: 0.95rem;
        font-weight: 400;
        color: var(--text-primary);
    }

    .distribution-header .total-amount {
        font-size: 1rem;
        font-weight: 400;
        color: var(--text-primary);
    }

    .progress-bar {
        display: flex;
        height: 24px;
        background: var(--line);
        border-radius: var(--radius-md);
        overflow: hidden;
    }

    .progress-segment {
        height: 100%;
        transition: width 0.3s ease;
    }

    .progress-segment:first-child {
        border-top-left-radius: 4px;
        border-bottom-left-radius: 4px;
    }

    .progress-segment:last-child {
        border-top-right-radius: 4px;
        border-bottom-right-radius: 4px;
    }

    /* Progress Bar & Tooltip Styles */
    .progress-bar {
        overflow: visible; /* 툴팁이 밖으로 나올 수 있게 */
        position: relative;
    }

    .progress-segment {
        position: relative;
        display: flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
    }

    .segment-label {
        font-size: 0.75rem;
        font-weight: 400;
        color: rgba(0, 0, 0, 0.6);
        white-space: nowrap;
        pointer-events: none;
    }

    /* Custom Tooltip */
    .custom-tooltip {
        position: absolute;
        bottom: 100%;
        left: 50%;
        transform: translateX(-50%) translateY(-8px);
        background: rgba(0, 0, 0, 0.85);
        color: white;
        padding: 12px;
        border-radius: var(--radius-md);
        font-size: 0.85rem;
        width: max-content;
        max-width: 250px;
        z-index: 100;
        opacity: 0;
        visibility: hidden;
        transition: all 0.2s ease;
        pointer-events: none;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
    }

    /* Tooltip Arrow */
    .custom-tooltip::after {
        content: '';
        position: absolute;
        top: 100%;
        left: 50%;
        transform: translateX(-50%);
        border-width: 6px;
        border-style: solid;
        border-color: rgba(0, 0, 0, 0.85) transparent transparent transparent;
    }

    .progress-segment:hover .custom-tooltip {
        opacity: 1;
        visibility: visible;
        transform: translateX(-50%) translateY(-12px);
    }

    .tooltip-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        margin-bottom: 4px;
        border-bottom: 1px solid rgba(255, 255, 255, 0.2);
        padding-bottom: 4px;
    }

    .tooltip-name {
        font-weight: 400;
        color: #fff;
    }

    .tooltip-amount {
        font-weight: 300;
        color: var(--ink);
    }

    .tooltip-percent {
        font-size: 0.8rem;
        color: rgba(255, 255, 255, 0.7);
        margin-bottom: 8px;
    }

    .tooltip-subs {
        font-size: 0.8rem;
    }

    .subs-label {
        color: rgba(255, 255, 255, 0.6);
        margin-bottom: 2px;
    }

    .subs-list {
        color: rgba(255, 255, 255, 0.9);
        line-height: 1.4;
        word-break: keep-all;
    }

    .amount-info {
        display: flex;
        align-items: center;
        gap: 8px;
    }

</style>