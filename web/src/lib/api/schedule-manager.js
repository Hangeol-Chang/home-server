import { buildUrl, ENDPOINTS, apiGet, apiPost, apiPut, apiDelete, apiPatch } from './config.js';

const API_BASE = buildUrl(ENDPOINTS.scheduleManager);

export async function getGoogleEvents(year, month) {
    return apiGet(`${API_BASE}/google-events`, { year, month });
}

export async function getGoogleEventsForWeek(startDate, endDate) {
    return apiGet(`${API_BASE}/google-events/week`, { start_date: startDate, end_date: endDate });
}

// --- Epic API ---

export async function getEpics() {
    return apiGet(`${API_BASE}/epics`);
}

export async function createEpic(epic) {
    return apiPost(`${API_BASE}/epics`, epic);
}

export async function updateEpic(epicId, epic) {
    return apiPut(`${API_BASE}/epics/${epicId}`, epic);
}

export async function deleteEpic(epicId) {
    return apiDelete(`${API_BASE}/epics/${epicId}`);
}

export async function getEpicTodos(epicId) {
    return apiGet(`${API_BASE}/epics/${epicId}/todos`);
}

// --- Todo API ---

export async function getTodos(startDate, endDate, includeCompleted = true) {
    const params = {};
    if (startDate) params.start_date = startDate;
    if (endDate) params.end_date = endDate;
    params.include_completed = includeCompleted;
    const todos = await apiGet(`${API_BASE}/todos`, params);
    // 캘린더 배치는 end_date를 쓰므로 표시용 날짜를 넣고, 저장된 값은 따로 둔다
    return todos.map((t) => ({ ...t, end_date: t.display_end, saved_end_date: t.end_date }));
}

export async function getOpenTodos(date) {
    return apiGet(`${API_BASE}/todos`, { open_as_of: date });
}

export async function createTodo(todo) {
    return apiPost(`${API_BASE}/todos`, todo);
}

export async function updateTodo(todoId, todo) {
    return apiPut(`${API_BASE}/todos/${todoId}`, todo);
}

export async function deleteTodo(todoId) {
    return apiDelete(`${API_BASE}/todos/${todoId}`);
}

export async function toggleTodoCompletion(todoId) {
    return apiPatch(`${API_BASE}/todos/${todoId}/toggle`);
}

export async function moveTodo(todoId, newStartDate, newEndDate) {
    return apiPatch(`${API_BASE}/todos/${todoId}/move`, null, {
        new_start_date: newStartDate,
        new_end_date: newEndDate
    });
}

// --- Weekly Timetable API ---

export async function getWeeklySchedules() {
    return apiGet(`${API_BASE}/weekly-schedules`);
}

export async function createWeeklySchedule(schedule) {
    return apiPost(`${API_BASE}/weekly-schedules`, schedule);
}

export async function updateWeeklySchedule(scheduleId, schedule) {
    return apiPut(`${API_BASE}/weekly-schedules/${scheduleId}`, schedule);
}

export async function deleteWeeklySchedule(scheduleId) {
    return apiDelete(`${API_BASE}/weekly-schedules/${scheduleId}`);
}
