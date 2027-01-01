from pydantic import BaseModel, StringConstraints
from typing import Annotated, Literal, Optional, List
from datetime import date, datetime

# --- Epics ---
EpicStatus = Literal["반복", "시작 전", "진행중", "완료"]
EpicTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

class EpicCreate(BaseModel):
    title: EpicTitle
    description: Optional[str] = None
    status: EpicStatus = "시작 전"
    parent_id: Optional[int] = None

class EpicUpdate(BaseModel):
    title: Optional[EpicTitle] = None
    description: Optional[str] = None
    status: Optional[EpicStatus] = None
    parent_id: Optional[int] = None  # null을 보내면 상위 해제

class Epic(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    status: EpicStatus
    parent_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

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
    epic_id: Optional[int] = None

class TodoCreate(TodoBase):
    pass

class TodoUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    color: Optional[str] = None
    epic_id: Optional[int] = None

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
