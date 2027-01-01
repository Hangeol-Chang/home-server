<script>
    import { onMount } from 'svelte';
    import { device } from '$lib/stores/device';
    import { getEpics, createEpic, updateEpic, deleteEpic, getEpicTodos } from '$lib/api/schedule-manager.js';

    const STATUSES = ['진행예정', '진행중', '완료됨', '반복'];

    let epics = $state([]);
    let editing = $state(null); // id가 없으면 새 epic
    let todos = $state([]);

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
        editing = { title: '', description: '', status: STATUSES[0] };
    }

    async function openEpic(epic) {
        todos = [];
        editing = { ...epic, description: epic.description ?? '' };
        try {
            const linked = await getEpicTodos(epic.id);
            if (editing?.id === epic.id) todos = linked;
        } catch (e) {
            alert(e.message);
        }
    }

    async function save() {
        const { id, title, description, status } = editing;
        if (!title.trim()) {
            alert('제목을 입력해주세요.');
            return;
        }
        try {
            const data = { title, description, status };
            await (id ? updateEpic(id, data) : createEpic(data));
            editing = null;
            await fetchEpics();
        } catch (e) {
            alert(e.message);
        }
    }

    async function remove() {
        if (!confirm(`'${editing.title}' epic을 삭제할까요? 연결된 할일은 남습니다.`)) return;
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

    <div class="table-wrapper">
        <table class="data-table">
            <thead>
                <tr>
                    <th>Name</th>
                    <th style="width: 100px; text-align: center;">상태</th>
                </tr>
            </thead>
            <tbody>
                {#each epics as epic}
                    <tr onclick={() => openEpic(epic)}>
                        <td class="title">{epic.title}</td>
                        <td class="text-center">{epic.status}</td>
                    </tr>
                {/each}
            </tbody>
        </table>
    </div>

    {#if editing}
        <div role="none" class="modal-overlay" class:mobile={$device.isMobile} class:tablet={$device.isTablet} onclick={() => editing = null}>
            <div role="none" class="modal-container" onclick={(e) => e.stopPropagation()}>
                <div class="chart-header">
                    <h3>{editing.id ? 'epic 수정' : '새 epic'}</h3>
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
                    <label for="epic-description">설명</label>
                    <textarea id="epic-description" bind:value={editing.description} rows="4"></textarea>
                </div>
                {#if editing.id}
                    <div class="form-group">
                        <!-- svelte-ignore a11y_label_has_associated_control -->
                        <label>할일</label>
                        <ul class="todo-list">
                            {#each todos as todo}
                                <li class:done={todo.is_completed}>
                                    <span>{todo.title}</span>
                                    <span class="dates">{todo.start_date} ~ {todo.end_date ?? ''}</span>
                                </li>
                            {:else}
                                <li>연결된 할일이 없습니다.</li>
                            {/each}
                        </ul>
                    </div>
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

    .title {
        font-weight: 300;
        color: var(--text-primary);
    }

    .todo-list {
        list-style: none;
        margin: 0;
        padding: 0;
        max-height: 200px;
        overflow-y: auto;
    }

    .todo-list li {
        display: flex;
        justify-content: space-between;
        gap: 8px;
        padding: 4px 0;
    }

    .todo-list li.done {
        opacity: 0.6;
    }

    .dates {
        white-space: nowrap;
    }
</style>
