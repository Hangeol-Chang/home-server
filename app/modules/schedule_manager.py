from fastapi import APIRouter, HTTPException, status, Query
from typing import List, Optional
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
import os
import requests
from icalendar import Calendar
from models.schedule import (
    Epic, EpicCreate, EpicUpdate,
    LongTermPlan, LongTermPlanCreate, LongTermPlanUpdate,
    Todo, TodoCreate, TodoUpdate,
    WeeklySchedule, WeeklyScheduleCreate, WeeklyScheduleUpdate
)
from utils.database import get_db_connection, build_update_clause
import sqlite3

router = APIRouter(
    prefix="/schedule-manager",
    tags=["Schedule Manager"],
    responses={404: {"description": "Not found"}}
)

# --- Epics ---

def _fetch_epic(cursor, epic_id: int) -> dict:
    cursor.execute("SELECT * FROM epics WHERE id = ?", (epic_id,))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Epic not found")
    return dict(row)


def _check_parent(cursor, epic_id: int, parent_id: Optional[int]):
    """상위가 있는 epic이고, 거슬러 올라가도 자신이 나오지 않아야 한다"""
    _check_epic(cursor, parent_id)
    if cursor.execute("""
        WITH RECURSIVE ancestors(id) AS (
            SELECT ?
            UNION
            SELECT epics.parent_id FROM epics JOIN ancestors USING (id)
        )
        SELECT 1 FROM ancestors WHERE id = ?
    """, (parent_id, epic_id)).fetchone():
        raise HTTPException(status_code=400, detail="자신이나 하위 epic은 상위로 지정할 수 없습니다.")


@router.get("/epics", response_model=List[Epic])
def get_epics():
    with get_db_connection() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM epics ORDER BY id")]


@router.post("/epics", response_model=Epic, status_code=status.HTTP_201_CREATED)
def create_epic(epic: EpicCreate):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")  # 검사와 저장 사이에 상위가 바뀌지 않게
        _check_epic(cursor, epic.parent_id)
        cursor.execute("INSERT INTO epics (title, description, status, parent_id) VALUES (?, ?, ?, ?)",
                       (epic.title, epic.description, epic.status, epic.parent_id))
        return _fetch_epic(cursor, cursor.lastrowid)


@router.put("/epics/{epic_id}", response_model=Epic)
def update_epic(epic_id: int, epic: EpicUpdate):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")  # 동시에 서로를 상위로 저장하지 못하게
        _fetch_epic(cursor, epic_id)
        # null은 버리되 parent_id: null은 상위 해제
        update_data = {k: v for k, v in epic.dict(exclude_unset=True).items() if v is not None or k == "parent_id"}
        if update_data.get("parent_id") is not None:
            _check_parent(cursor, epic_id, update_data["parent_id"])
        if update_data:
            set_clause, values = build_update_clause(update_data, touch_updated_at=True)
            cursor.execute(f"UPDATE epics SET {set_clause} WHERE id = ?", values + [epic_id])
        return _fetch_epic(cursor, epic_id)


@router.delete("/epics/{epic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_epic(epic_id: int):
    """epic 삭제. 할 일과 하위 epic은 남기고 연결만 해제"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        _fetch_epic(cursor, epic_id)
        cursor.execute("UPDATE todos SET epic_id = NULL WHERE epic_id = ?", (epic_id,))
        cursor.execute("UPDATE epics SET parent_id = NULL WHERE parent_id = ?", (epic_id,))
        cursor.execute("DELETE FROM epics WHERE id = ?", (epic_id,))


@router.get("/epics/{epic_id}/todos", response_model=List[Todo])
def get_epic_todos(epic_id: int):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        _fetch_epic(cursor, epic_id)
        cursor.execute(TODO_SELECT + " WHERE epic_id = :epic_id ORDER BY start_date, created_at",
                       {"today": _today(), "epic_id": epic_id})
        return [dict(row) for row in cursor.fetchall()]

# --- Long Term Plans ---

@router.get("/long-term-plans", response_model=List[LongTermPlan])
def get_long_term_plans(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None
):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        query = "SELECT * FROM long_term_plans WHERE 1=1"
        params = []
        
        # Overlap check: (StartA <= EndB) and (EndA >= StartB)
        if start_date and end_date:
            query += " AND start_date <= ? AND end_date >= ?"
            params.extend([end_date, start_date])
            
        cursor.execute(query, params)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

@router.post("/long-term-plans", response_model=LongTermPlan, status_code=status.HTTP_201_CREATED)
def create_long_term_plan(plan: LongTermPlanCreate):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO long_term_plans (title, description, start_date, end_date, color, progress)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (plan.title, plan.description, plan.start_date, plan.end_date, plan.color, plan.progress))
        plan_id = cursor.lastrowid
        
        cursor.execute("SELECT * FROM long_term_plans WHERE id = ?", (plan_id,))
        return dict(cursor.fetchone())

@router.put("/long-term-plans/{plan_id}", response_model=LongTermPlan)
def update_long_term_plan(plan_id: int, plan: LongTermPlanUpdate):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM long_term_plans WHERE id = ?", (plan_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Plan not found")
            
        update_data = plan.dict(exclude_unset=True)
        if not update_data:
            cursor.execute("SELECT * FROM long_term_plans WHERE id = ?", (plan_id,))
            return dict(cursor.fetchone())

        set_clause, values = build_update_clause(update_data)
        values.append(plan_id)

        cursor.execute(f"UPDATE long_term_plans SET {set_clause} WHERE id = ?", values)
        
        cursor.execute("SELECT * FROM long_term_plans WHERE id = ?", (plan_id,))
        return dict(cursor.fetchone())

@router.delete("/long-term-plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_long_term_plan(plan_id: int):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM long_term_plans WHERE id = ?", (plan_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Plan not found")

# --- Google Calendar Events ---

def _fetch_google_events(range_start: date, range_end: date):
    """Fetch events from Google Calendar via iCal URL that overlap [range_start, range_end]."""
    ics_url = os.getenv("GOOGLE_CALENDAR_ICS_URL")
    if not ics_url:
        print("GOOGLE_CALENDAR_ICS_URL not set")
        return []

    try:
        response = requests.get(ics_url, timeout=10)
        response.raise_for_status()
        cal = Calendar.from_ical(response.content)

        events = []

        for component in cal.walk():
            if component.name == "VEVENT":
                summary = str(component.get('summary'))
                dtstart_prop = component.get('dtstart')
                dtend_prop = component.get('dtend')

                if not dtstart_prop:
                    continue

                dtstart = dtstart_prop.dt

                if dtend_prop:
                    dtend = dtend_prop.dt
                else:
                    # If no end date, assume 1 day (or same time)
                    dtend = dtstart

                # Normalize to date objects
                if isinstance(dtstart, datetime):
                    start_d = dtstart.date()
                else:
                    start_d = dtstart

                if isinstance(dtend, datetime):
                    end_d = dtend.date()
                else:
                    # For all-day events (date type), dtend is exclusive in iCal
                    # We want inclusive for our frontend logic
                    end_d = dtend - timedelta(days=1)

                # Check overlap with the requested range
                # (Start <= RangeEnd) and (End >= RangeStart)
                if start_d <= range_end and end_d >= range_start:
                    events.append({
                        "title": summary,
                        "start_date": start_d.isoformat(),
                        "end_date": end_d.isoformat(),
                        "color": "#4285F4", # Google Blue
                        "source": "google"
                    })

        return events

    except Exception as e:
        print(f"Error fetching Google Calendar: {e}")
        return []


@router.get("/google-events")
def get_google_events(year: int, month: int):
    """Fetch Google Calendar events overlapping the given month."""
    month_start = date(year, month, 1)
    if month == 12:
        month_end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        month_end = date(year, month + 1, 1) - timedelta(days=1)

    return _fetch_google_events(month_start, month_end)


@router.get("/google-events/week")
def get_google_events_for_week(start_date: date, end_date: date):
    """Fetch Google Calendar events overlapping the given date range."""
    return _fetch_google_events(start_date, end_date)


# --- Todo Items ---

def _today() -> date:
    # 서버 시계는 UTC
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


# 완료 여부는 저장하지 않는다. 열린 할 일은 오늘까지(미래 시작이면 시작일만) 그린다.
TODO_SELECT = """
    SELECT *, end_date IS NOT NULL AS is_completed,
           COALESCE(end_date, MAX(start_date, :today)) AS display_end
    FROM todos
"""


def _fetch_todo(cursor, todo_id: int) -> dict:
    cursor.execute(TODO_SELECT + " WHERE id = :id", {"today": _today(), "id": todo_id})
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Todo not found")
    return dict(row)


def _check_epic(cursor, epic_id: Optional[int]):
    if epic_id is not None and not cursor.execute("SELECT 1 FROM epics WHERE id = ?", (epic_id,)).fetchone():
        raise HTTPException(status_code=400, detail="없는 epic입니다.")


def _check_dates(start: Optional[date], end: Optional[date]):
    if start is None:
        raise HTTPException(status_code=400, detail="시작일이 필요합니다.")
    if end is None:
        return
    if end < start:
        raise HTTPException(status_code=400, detail="종료일은 시작일보다 빠를 수 없습니다.")
    if end > _today():
        raise HTTPException(status_code=400, detail="종료일은 오늘 이후일 수 없습니다.")


@router.get("/todos", response_model=List[Todo])
def get_todos(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    include_completed: bool = True,
    open_as_of: Optional[date] = None
):
    """지정된 날짜 범위의 할일 목록 조회. open_as_of: 그 날까지 시작한 열린 할 일만"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        query = f"SELECT * FROM ({TODO_SELECT}) WHERE 1=1"
        params = {"today": _today()}

        # Overlap check: (StartA <= EndB) and (EndA >= StartB)
        if start_date and end_date:
            query += " AND start_date <= :range_end AND display_end >= :range_start"
            params.update(range_start=start_date, range_end=end_date)

        if open_as_of:
            query += " AND end_date IS NULL AND start_date <= :open_as_of"
            params["open_as_of"] = open_as_of

        if not include_completed:
            query += " AND end_date IS NULL"

        query += " ORDER BY start_date, created_at"
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]


@router.post("/todos", response_model=Todo, status_code=status.HTTP_201_CREATED)
def create_todo(todo: TodoCreate):
    """새 할일 생성"""
    _check_dates(todo.start_date, todo.end_date)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        _check_epic(cursor, todo.epic_id)
        now = datetime.now()
        cursor.execute("""
            INSERT INTO todos (title, description, start_date, end_date, color, epic_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (todo.title, todo.description, todo.start_date, todo.end_date, todo.color, todo.epic_id, now, now))
        return _fetch_todo(cursor, cursor.lastrowid)


@router.get("/todos/{todo_id}", response_model=Todo)
def get_todo(todo_id: int):
    """특정 할일 조회"""
    with get_db_connection() as conn:
        return _fetch_todo(conn.cursor(), todo_id)


def _update_todo(cursor, todo_id: int, update_data: dict) -> dict:
    current = Todo(**_fetch_todo(cursor, todo_id))
    start = update_data.get("start_date", current.start_date)
    end = update_data.get("end_date", current.end_date)
    # 날짜를 바꿀 때만 검사: 종료일이 미래인 기존 완료 기록도 제목 등은 고칠 수 있다
    if (start, end) != (current.start_date, current.end_date):
        _check_dates(start, end)
    _check_epic(cursor, update_data.get("epic_id"))

    if update_data:
        update_data["updated_at"] = datetime.now()
        set_clause, values = build_update_clause(update_data)
        cursor.execute(f"UPDATE todos SET {set_clause} WHERE id = ?", values + [todo_id])
    return _fetch_todo(cursor, todo_id)


@router.put("/todos/{todo_id}", response_model=Todo)
def update_todo(todo_id: int, todo: TodoUpdate):
    """할일 수정"""
    with get_db_connection() as conn:
        return _update_todo(conn.cursor(), todo_id, todo.dict(exclude_unset=True))


@router.delete("/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_todo(todo_id: int):
    """할일 삭제"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Todo not found")


@router.patch("/todos/{todo_id}/toggle", response_model=Todo)
def toggle_todo_completion(todo_id: int):
    """할일 완료 상태 토글: 열린 할 일은 오늘 종료, 완료된 할 일은 다시 열기"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        is_open = _fetch_todo(cursor, todo_id)["end_date"] is None
        return _update_todo(cursor, todo_id, {"end_date": _today() if is_open else None})


@router.patch("/todos/{todo_id}/move", response_model=Todo)
def move_todo(todo_id: int, new_start_date: date, new_end_date: Optional[date] = None):
    """할일 날짜 이동 (드래그 앤 드롭용). 열린 할 일은 시작일만 옮긴다."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        data = {"start_date": new_start_date}
        if _fetch_todo(cursor, todo_id)["end_date"] is not None:
            if new_end_date is None:
                raise HTTPException(status_code=400, detail="완료된 할 일은 종료일이 필요합니다.")
            data["end_date"] = new_end_date
        return _update_todo(cursor, todo_id, data)


# --- Weekly Timetable Schedules ---

@router.get("/weekly-schedules", response_model=List[WeeklySchedule])
def get_weekly_schedules():
    """주간 타임테이블 일정 목록 조회"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM weekly_schedules ORDER BY day_of_week, start_time")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


@router.post("/weekly-schedules", response_model=WeeklySchedule, status_code=status.HTTP_201_CREATED)
def create_weekly_schedule(schedule: WeeklyScheduleCreate):
    """새 주간 타임테이블 일정 생성"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        now = datetime.now()
        cursor.execute("""
            INSERT INTO weekly_schedules (title, description, day_of_week, start_time, end_time, color, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (schedule.title, schedule.description, schedule.day_of_week, schedule.start_time, schedule.end_time, schedule.color, now, now))
        schedule_id = cursor.lastrowid
        
        cursor.execute("SELECT * FROM weekly_schedules WHERE id = ?", (schedule_id,))
        return dict(cursor.fetchone())


@router.get("/weekly-schedules/{schedule_id}", response_model=WeeklySchedule)
def get_weekly_schedule(schedule_id: int):
    """특정 주간 타임테이블 일정 조회"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM weekly_schedules WHERE id = ?", (schedule_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Weekly schedule not found")
        return dict(row)


@router.put("/weekly-schedules/{schedule_id}", response_model=WeeklySchedule)
def update_weekly_schedule(schedule_id: int, schedule: WeeklyScheduleUpdate):
    """주간 타임테이블 일정 수정"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM weekly_schedules WHERE id = ?", (schedule_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Weekly schedule not found")
            
        update_data = schedule.dict(exclude_unset=True)
        if not update_data:
            cursor.execute("SELECT * FROM weekly_schedules WHERE id = ?", (schedule_id,))
            return dict(cursor.fetchone())

        update_data['updated_at'] = datetime.now()
        set_clause, values = build_update_clause(update_data)
        values.append(schedule_id)

        cursor.execute(f"UPDATE weekly_schedules SET {set_clause} WHERE id = ?", values)
        
        cursor.execute("SELECT * FROM weekly_schedules WHERE id = ?", (schedule_id,))
        return dict(cursor.fetchone())


@router.delete("/weekly-schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_weekly_schedule(schedule_id: int):
    """주간 타임테이블 일정 삭제"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM weekly_schedules WHERE id = ?", (schedule_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Weekly schedule not found")

