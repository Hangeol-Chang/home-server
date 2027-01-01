from pydantic import BaseModel
from typing import Optional, List
from datetime import date, datetime

# --- Recurring Schedules ---
class RecurringScheduleBase(BaseModel):
    title: str
    description: Optional[str] = None
    cycle_weeks: int = 1
    day_of_week: Optional[int] = None # 0: Mon, 6: Sun
    start_date: date
    is_active: bool = True

class RecurringScheduleCreate(RecurringScheduleBase):
    pass

class RecurringScheduleUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    cycle_weeks: Optional[int] = None
    day_of_week: Optional[int] = None
    start_date: Optional[date] = None
    is_active: Optional[bool] = None

class RecurringSchedule(RecurringScheduleBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

# --- Schedule Logs ---
class ScheduleLogBase(BaseModel):
    schedule_id: int
    cycle_start_date: date
    is_completed: bool = False
    notes: Optional[str] = None

class ScheduleLogCreate(ScheduleLogBase):
    pass

class ScheduleLogUpdate(BaseModel):
    is_completed: Optional[bool] = None
    notes: Optional[str] = None
    completed_at: Optional[datetime] = None

class ScheduleLog(ScheduleLogBase):
    id: int
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# --- Long Term Plans ---
class LongTermPlanBase(BaseModel):
    title: str
    description: Optional[str] = None
    start_date: date
    end_date: date
    color: Optional[str] = None
    progress: int = 0

class LongTermPlanCreate(LongTermPlanBase):
    pass

class LongTermPlanUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    color: Optional[str] = None
    progress: Optional[int] = None

class LongTermPlan(LongTermPlanBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

# --- Todo Items ---
class TodoBase(BaseModel):
    title: str
    description: Optional[str] = None
    start_date: date
    end_date: Optional[date] = None  # 없으면 열린 할 일
    color: Optional[str] = "#10B981"  # 기본 녹색

class TodoCreate(TodoBase):
    pass

class TodoUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    color: Optional[str] = None

class Todo(TodoBase):
    id: int
    is_completed: bool
    display_end: date  # 캘린더에 그릴 마지막 날
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# --- Weekly Timetable Schedules ---
class WeeklyScheduleBase(BaseModel):
    title: str
    description: Optional[str] = None
    day_of_week: int  # 0: 일요일, 6: 토요일
    start_time: str  # HH:MM 형식
    end_time: str    # HH:MM 형식
    color: Optional[str] = "#4ECDC4"

class WeeklyScheduleCreate(WeeklyScheduleBase):
    pass

class WeeklyScheduleUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    day_of_week: Optional[int] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    color: Optional[str] = None

class WeeklySchedule(WeeklyScheduleBase):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
