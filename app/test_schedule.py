"""실행: cd app && .venv/bin/python test_schedule.py"""
import sqlite3
import tempfile
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException

from models.schedule import Todo, TodoCreate, TodoUpdate
from modules import schedule_manager as sm
from utils import database

today = sm._today()
day = lambda n: today + timedelta(days=n)


def rejected(call):
    try:
        call()
    except HTTPException as e:
        assert e.status_code == 400, e.detail
    else:
        raise AssertionError("저장이 거부되어야 함")


def todos(**kwargs):
    args = {"start_date": None, "end_date": None, "include_completed": True, "open_as_of": None}
    return [Todo(**row) for row in sm.get_todos(**{**args, **kwargs})]


with tempfile.TemporaryDirectory() as tmp:
    database.DB_PATH = Path(tmp, "test.db")

    # 이관: 예전 구조의 DB를 두 번 초기화
    old = sqlite3.connect(database.DB_PATH)
    old.execute("""CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT,
        start_date DATE NOT NULL, end_date DATE NOT NULL, color TEXT, is_completed BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    old.executemany("INSERT INTO todos (id, title, start_date, end_date, is_completed) VALUES (?, ?, ?, ?, ?)",
                    [(3, "완료", day(-5), day(-4), 1), (7, "미완료", day(-3), day(-3), 0), (9, "미래 완료", day(1), day(2), 1)])
    old.commit()
    old.close()

    database.init_database()
    database.init_database()
    assert [(t.id, t.end_date, t.is_completed) for t in todos()] == [(3, day(-4), True), (7, None, False), (9, day(2), True)]
    backup = sqlite3.connect(f"{database.DB_PATH}.bak-todos")
    assert backup.execute("SELECT COUNT(*), SUM(is_completed) FROM todos").fetchone() == (3, 2)
    backup.close()

    # 날짜를 안 바꾼 수정은 미래 종료일이어도 저장
    assert sm.update_todo(9, TodoUpdate(title="새 제목", start_date=day(1), end_date=day(2)))["title"] == "새 제목"

    # REQ-09, REQ-13
    opened = Todo(**sm.create_todo(TodoCreate(title="열림", start_date=day(-3))))
    assert (opened.end_date, opened.is_completed, opened.display_end) == (None, False, today)
    future = Todo(**sm.create_todo(TodoCreate(title="내일", start_date=day(1))))
    assert future.display_end == day(1)
    assert opened.id in [t.id for t in todos(start_date=today, end_date=today)]
    assert future.id not in [t.id for t in todos(start_date=today, end_date=today)]

    # REQ-10
    assert sm.create_todo(TodoCreate(title="하루", start_date=today, end_date=today))["is_completed"]

    # REQ-11
    assert [t.title for t in todos(open_as_of=day(-3))] == ["미완료", "열림"]
    assert [t.title for t in todos(open_as_of=day(-4))] == []

    # REQ-12
    assert sm.update_todo(opened.id, TodoUpdate(end_date=day(-1)))["end_date"] == day(-1).isoformat()

    # REQ-15, REQ-14
    assert sm.toggle_todo_completion(opened.id)["end_date"] is None
    assert sm.toggle_todo_completion(opened.id)["end_date"] == today.isoformat()
    rejected(lambda: sm.toggle_todo_completion(future.id))

    # REQ-16: 저장, 수정, 드래그
    rejected(lambda: sm.create_todo(TodoCreate(title="x", start_date=today, end_date=day(1))))
    rejected(lambda: sm.create_todo(TodoCreate(title="x", start_date=today, end_date=day(-1))))
    rejected(lambda: sm.update_todo(3, TodoUpdate(end_date=day(1))))
    rejected(lambda: sm.update_todo(3, TodoUpdate(start_date=day(-1))))
    rejected(lambda: sm.update_todo(3, TodoUpdate(start_date=None)))
    rejected(lambda: sm.move_todo(3, day(1), day(1)))
    rejected(lambda: sm.move_todo(3, day(-1), None))
    kept = sm.get_todo(3)
    assert (kept["start_date"], kept["end_date"]) == (day(-5).isoformat(), day(-4).isoformat())

    # 드래그: 완료는 양끝, 열린 할 일은 시작일만
    assert sm.move_todo(3, day(-2), day(-1))["end_date"] == day(-1).isoformat()
    moved = sm.move_todo(7, day(2), day(2))
    assert (moved["start_date"], moved["end_date"]) == (day(2).isoformat(), None)

print("OK")
