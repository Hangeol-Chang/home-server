<script>
    import { onMount } from 'svelte';
    import { ChevronDown, ChevronRight } from '@lucide/svelte';
    import { device } from '$lib/stores/device';
    import { getEpics, createEpic, updateEpic, deleteEpic, getEpicTodos } from '$lib/api/schedule-manager.js';
    import SegmentedControl from '$lib/components/ui/SegmentedControl.svelte';
    import { moveEpic, storyStatus } from './epic-move.js';
    import TodoFormModal from './TodoFormModal.svelte';
    import { CHART_COLORS } from '$lib/constants.js';

    let { onStoryChange = () => {} } = $props();

    // 열 순서이기도 하다
    const STATUSES = ['반복', '시작 전', '진행중', '완료'];
    const COLORS = { 반복: CHART_COLORS[6], '시작 전': CHART_COLORS[3], 진행중: CHART_COLORS[2], 완료: CHART_COLORS[12] };
    const TABS = [{ value: 'board', label: 'Board' }, { value: 'backlog', label: 'Backlog' }];
    const key = (epic) => `EPIC-${epic.id}`;

    let tab = $state('board');
    let dragged = $state(null);
    let showDone = $state(false);

    let epics = $state([]);
    let editing = $state(null); // id가 없으면 새 epic
    let todos = $state([]);
    let story = $state(null);
    let showStory = $state(false);
    let today = $state('');
    let children = $derived(editing?.id ? epics.filter((e) => e.parent_id === editing.id) : []);

    onMount(fetchEpics);

    async function fetchEpics() {
        try {
            epics = await getEpics();
        } catch (e) {
            console.error(e);
        }
    }

    function openNew() {
        todos = [];
        editing = { title: '', description: '', status: '시작 전', parent_id: null };
    }

    async function openEpic(epic) {
        todos = [];
        today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' });
        editing = { ...epic, description: epic.description ?? '' };
        try {
            const linked = await getEpicTodos(epic.id);
            if (editing?.id === epic.id) todos = linked;
        } catch (e) {
            alert(e.message);
        }
    }

    function openStory(todo) {
        // 폼은 저장된 종료일을 saved_end_date에서 읽는다
        story = { ...todo, saved_end_date: todo.end_date };
        showStory = true;
    }

    async function storyChanged() {
        onStoryChange();
        const id = editing?.id;
        if (!id) return;
        try {
            const linked = await getEpicTodos(id);
            if (editing?.id === id) todos = linked;
        } catch (e) {
            alert(e.message);
        }
    }

    async function drop(status) {
        const epic = dragged;
        dragged = null;
        try {
            if (await moveEpic(epic, status, updateEpic)) await fetchEpics();
        } catch (e) {
            alert(e.message);
        }
    }

    async function save() {
        const { id, title, description, status, parent_id } = editing;
        if (!title.trim()) {
            alert('제목을 입력해주세요.');
            return;
        }
        try {
            const data = { title, description, status, parent_id };
            await (id ? updateEpic(id, data) : createEpic(data));
            editing = null;
            await fetchEpics();
        } catch (e) {
            alert(e.message);
        }
    }

    async function remove() {
        if (!confirm(`'${editing.title}' epic을 삭제할까요? 연결된 할일과 하위 epic은 남습니다.`)) return;
        try {
            await deleteEpic(editing.id);
            editing = null;
            await fetchEpics();
        } catch (e) {
            alert(e.message);
        }
    }
</script>

<div class="module-container">
    <div class="header">
        <h3>epic</h3>
        <button class="add-btn" onclick={openNew}>+ epic 추가</button>
    </div>

    <div class="tabs">
        <SegmentedControl options={TABS} bind:value={tab} aria-label="epic 보기" />
    </div>

    {#snippet pill(status)}
        <span class="pill" style="background-color: {COLORS[status]};">{status}</span>
    {/snippet}

    {#if tab === 'board'}
        <div class="board">
            {#each STATUSES as status}
                <section
                    class="column"
                    aria-label={status}
                    ondragover={(e) => dragged && e.preventDefault()}
                    ondrop={(e) => { e.preventDefault(); drop(status); }}
                >
                    <div class="column-head">
                        {@render pill(status)}
                        {#if status === '완료'}
                            <button
                                type="button"
                                class="toggle"
                                onclick={() => showDone = !showDone}
                                aria-expanded={showDone}
                                aria-label={showDone ? '완료 접기' : '완료 펼치기'}
                            >
                                {#if showDone}<ChevronDown size={16} />{:else}<ChevronRight size={16} />{/if}
                            </button>
                        {/if}
                    </div>
                    {#each epics.filter((e) => e.status === status && (status !== '완료' || showDone)) as epic (epic.id)}
                        <button
                            type="button"
                            class="card"
                            draggable={!$device.isTablet}
                            ondragstart={(e) => { dragged = epic; e.dataTransfer.setData('text/plain', key(epic)); }}
                            ondragend={() => dragged = null}
                            onclick={() => openEpic(epic)}
                        >
                            <span class="key">
                                {key(epic)}{#if epic.parent_id} · 상위 {key({ id: epic.parent_id })}{/if}
                            </span>
                            <span class="title">{epic.title}</span>
                        </button>
                    {/each}
                </section>
            {/each}
        </div>
    {:else}
        <div class="table-wrapper">
            <table class="data-table">
                <thead>
                    <tr>
                        <th>키</th>
                        <th>제목</th>
                        <th>상태</th>
                        <th>상위</th>
                    </tr>
                </thead>
                <tbody>
                    {#each epics as epic (epic.id)}
                        <tr onclick={() => openEpic(epic)}>
                            <td class="key">{key(epic)}</td>
                            <td><button type="button" class="row-title title">{epic.title}</button></td>
                            <td>{@render pill(epic.status)}</td>
                            <td class="key">{epic.parent_id ? key({ id: epic.parent_id }) : ''}</td>
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>
    {/if}

    {#if editing}
        <div role="none" class="modal-overlay panel-overlay" class:mobile={$device.isMobile} class:tablet={$device.isTablet} onclick={() => editing = null}>
            <div role="none" class="modal-container" onclick={(e) => e.stopPropagation()}>
                <div class="chart-header">
                    <h3>{editing.id ? `${key(editing)} 수정` : '새 epic'}</h3>
                </div>

                <div class="form-group">
                    <label for="epic-title">제목</label>
                    <input id="epic-title" type="text" bind:value={editing.title} />
                </div>
                {#if editing.id}
                    <div class="form-group">
                        <label for="epic-status">상태</label>
                        <select id="epic-status" bind:value={editing.status}>
                            {#each STATUSES as s}
                                <option value={s}>{s}</option>
                            {/each}
                        </select>
                    </div>
                {/if}
                <div class="form-group">
                    <label for="epic-parent">상위 epic</label>
                    <select id="epic-parent" bind:value={editing.parent_id}>
                        <option value={null}>없음</option>
                        {#each epics.filter((e) => e.id !== editing.id) as e (e.id)}
                            <option value={e.id}>{key(e)} {e.title}</option>
                        {/each}
                    </select>
                </div>
                <div class="form-group">
                    <label for="epic-description">설명</label>
                    <textarea id="epic-description" bind:value={editing.description} rows="4"></textarea>
                </div>
                {#if editing.id}
                    <h4>하위 epic</h4>
                    <ul class="linked-list">
                        {#each children as child (child.id)}
                            <li>
                                <span class="key">{key(child)}</span>
                                <span class="title">{child.title}</span>
                                {@render pill(child.status)}
                            </li>
                        {:else}
                            <li>하위 epic이 없습니다.</li>
                        {/each}
                    </ul>
                    <h4>story</h4>
                    <ul class="linked-list">
                        {#each todos as todo (todo.id)}
                            <li>
                                <span class="key">STORY-{todo.id}</span>
                                <button type="button" class="row-title title" onclick={() => openStory(todo)}>
                                    {todo.title}
                                    <span class="key">{todo.start_date} ~ {todo.end_date ?? ''}</span>
                                </button>
                                {@render pill(storyStatus(todo, today))}
                            </li>
                        {:else}
                            <li>연결된 story가 없습니다.</li>
                        {/each}
                    </ul>
                {/if}
                <div class="form-actions">
                    {#if editing.id}
                        <button class="btn-danger" style="margin-right: auto;" onclick={remove}>삭제</button>
                    {/if}
                    <button class="btn-cancel" onclick={() => editing = null}>취소</button>
                    <button class="btn-submit" onclick={save}>저장</button>
                </div>
            </div>
        </div>
    {/if}

    <TodoFormModal bind:visible={showStory} todo={story} onSuccess={storyChanged} />
</div>

<style>
    .header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 1rem;
    }

    tr {
        cursor: pointer;
    }

    .tabs {
        margin-bottom: 0.75rem;
    }

    .board {
        display: grid;
        grid-template-columns: repeat(4, minmax(160px, 1fr));
        overflow-x: auto;
    }

    .column {
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-height: 120px;
        padding: 8px;
    }

    .column + .column {
        border-left: 1px solid var(--line);
    }

    .column-head {
        display: flex;
        align-items: center;
        gap: 4px;
    }

    .toggle {
        display: inline-flex;
        padding: 2px;
        border: none;
        background: none;
        color: var(--ink-muted);
        cursor: pointer;
    }

    .card {
        display: flex;
        flex-direction: column;
        gap: 0;
        padding: 8px;
        border: 1px solid var(--line);
        border-radius: var(--radius-md);
        background: var(--surface, #fff);
        font: inherit;
        text-align: left;
        overflow-wrap: anywhere;
        cursor: pointer;
    }

    .key {
        font-size: 0.6rem;
        opacity: 0.6;
        line-height: 1;
        color: var(--ink-muted);
        white-space: nowrap;
    }

    .pill {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        color: #1f2937;
        font-size: 0.75rem;
        white-space: nowrap;
    }

    .row-title {
        padding: 0;
        border: none;
        background: none;
        font: inherit;
        text-align: left;
        cursor: pointer;
    }

    .title {
        font-weight: 300;
        color: var(--text-primary);
    }

    h4 {
        margin: 0 0 4px;
        font-size: 0.9rem;
        font-weight: 400;
    }

    .linked-list {
        list-style: none;
        margin: 0 0 16px;
        padding: 0;
    }

    .linked-list li {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 4px 0;
    }

    .linked-list .title {
        flex: 1;
        min-width: 0;
        overflow-wrap: anywhere;
    }

    .linked-list .title .key {
        display: block;
    }

    .linked-list .pill {
        flex-shrink: 0;
    }
</style>
