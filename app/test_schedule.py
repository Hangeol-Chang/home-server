"""실행: cd app && .venv/bin/python test_schedule.py"""
import sqlite3
import tempfile
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException

from pydantic import ValidationError

from models.schedule import EpicCreate, EpicUpdate, Todo, TodoCreate, TodoUpdate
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


def epic_checks():
    # REQ-05: 두 번 초기화했지만 3개, 상태 반복
    epics = sm.get_epics()
    assert [(e["title"], e["description"], e["status"]) for e in epics] == [
        ("독서", "매달", "반복"), ("정비", "", "반복"), ("운동", None, "반복")]

    # REQ-02, REQ-03
    epic = sm.create_epic(EpicCreate(title=" 새 epic "))
    assert (epic["title"], epic["status"]) == ("새 epic", "시작 전")
    for bad in (lambda: EpicCreate(title="  "), lambda: EpicUpdate(status="보류"),
                lambda: EpicCreate(title="x", status="진행예정")):
        try:
            bad()
            raise AssertionError("거부되어야 함")
        except ValidationError:
            pass
    assert sm.update_epic(epic["id"], EpicUpdate(status="진행중", title="바뀜"))["status"] == "진행중"

    # REQ-06, REQ-07
    linked = sm.create_todo(TodoCreate(title="연결", start_date=day(-2), epic_id=epic["id"]))
    done = sm.create_todo(TodoCreate(title="끝", start_date=today, end_date=today))
    assert done["epic_id"] is None
    sm.update_todo(done["id"], TodoUpdate(epic_id=epic["id"]))
    assert [(t["title"], t["end_date"]) for t in sm.get_epic_todos(epic["id"])] == [
        ("연결", None), ("끝", today.isoformat())]
    assert sm.update_todo(done["id"], TodoUpdate(epic_id=None))["epic_id"] is None
    rejected(lambda: sm.create_todo(TodoCreate(title="x", start_date=today, epic_id=999)))
    rejected(lambda: sm.update_todo(done["id"], TodoUpdate(epic_id=999)))

    # REQ-08
    sm.delete_epic(epic["id"])
    assert sm.get_todo(linked["id"])["epic_id"] is None
    for missing in (lambda: sm.delete_epic(epic["id"]), lambda: sm.get_epic_todos(999),
                    lambda: sm.update_epic(999, EpicUpdate(title="x"))):
        try:
            missing()
            raise AssertionError("404여야 함")
        except HTTPException as e:
            assert e.status_code == 404

    # 지운 epic은 재시작해도 되살아나지 않는다
    for e in sm.get_epics():
        sm.delete_epic(e["id"])
    database.init_database()
    assert sm.get_epics() == []


def parent_checks():
    new = lambda title, **kw: sm.create_epic(EpicCreate(title=title, **kw))["id"]
    parents = lambda: {e["id"]: e["parent_id"] for e in sm.get_epics()}
    a = new("A")
    b = new("B")
    c = new("C", parent_id=b)

    # REQ-08: 지정, 부분 수정은 유지, null은 해제, 없는 epic은 거부
    assert sm.update_epic(b, EpicUpdate(parent_id=a))["parent_id"] == a
    assert sm.update_epic(b, EpicUpdate(status="진행중"))["parent_id"] == a
    assert sm.update_epic(b, EpicUpdate(parent_id=None))["parent_id"] is None
    sm.update_epic(b, EpicUpdate(parent_id=a))
    rejected(lambda: sm.update_epic(b, EpicUpdate(parent_id=999)))
    rejected(lambda: new("x", parent_id=999))

    # REQ-09: 자신, 자식, 손자는 거부하고 모든 값 유지
    before = sm.get_epics()
    for descendant in (a, b, c):
        rejected(lambda: sm.update_epic(a, EpicUpdate(title="바뀌면 안 됨", parent_id=descendant)))
    assert sm.get_epics() == before

    # REQ-10: 하위는 남고 상위만 없어진다. 손자의 연결은 그대로
    story = sm.create_todo(TodoCreate(title="story", start_date=today, epic_id=a))
    sm.delete_epic(a)
    assert (parents()[b], parents()[c]) == (None, b)
    assert sm.get_todo(story["id"])["epic_id"] is None


with tempfile.TemporaryDirectory() as tmp:
    database.DB_PATH = Path(tmp, "test.db")

    # 이관: 예전 구조의 DB를 두 번 초기화
    old = sqlite3.connect(database.DB_PATH)
    old.execute("""CREATE TABLE todos (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT,
        start_date DATE NOT NULL, end_date DATE NOT NULL, color TEXT, is_completed BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    old.executemany("INSERT INTO todos (id, title, start_date, end_date, is_completed) VALUES (?, ?, ?, ?, ?)",
                    [(3, "완료", day(-5), day(-4), 1), (7, "미완료", day(-3), day(-3), 0), (9, "미래 완료", day(1), day(2), 1)])
    old.execute("""CREATE TABLE recurring_schedules (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
        description TEXT, cycle_weeks INTEGER NOT NULL DEFAULT 1, day_of_week INTEGER, start_date DATE NOT NULL,
        is_active BOOLEAN DEFAULT TRUE, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    old.executemany("INSERT INTO recurring_schedules (title, description, start_date) VALUES (?, ?, ?)",
                    [("독서", "매달", day(-30)), ("정비", "", day(-30)), ("운동", None, day(-30))])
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

    epic_checks()
    parent_checks()


# 이관 전 백업: 이미 end_date 구조인 DB에는 epic_id를 붙이기 전의 상태가 남는다
with tempfile.TemporaryDirectory() as tmp:
    database.DB_PATH = Path(tmp, "test.db")
    database.init_database()
    with database.get_db_connection() as conn:
        conn.execute("DROP TABLE epics")
        conn.execute("ALTER TABLE todos DROP COLUMN epic_id")
    database.init_database()
    backup = sqlite3.connect(f"{database.DB_PATH}.bak-epics")
    assert "epic_id" not in [r[1] for r in backup.execute("PRAGMA table_info(todos)")]
    backup.close()
    assert sm.create_todo(TodoCreate(title="x", start_date=today))["epic_id"] is None

# epic 상태 이관: 옛 CHECK의 epics를 두 번 초기화
with tempfile.TemporaryDirectory() as tmp:
    database.DB_PATH = Path(tmp, "test.db")
    database.init_database()
    with database.get_db_connection() as conn:
        conn.execute("DROP TABLE epics")
        conn.execute(database.EPICS_SCHEMA.replace("'시작 전'", "'진행예정'").replace("'완료'", "'완료됨'"))
        conn.executemany("INSERT INTO epics (id, title, description, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                         [(i, f"e{i}", None, s, "2020-01-01 00:00:00", "2020-02-02 00:00:00")
                          for i, s in [(2, "진행예정"), (4, "완료됨"), (5, "진행중"), (7, "반복"), (9, "반복")]])
        conn.execute("DELETE FROM epics WHERE id = 9")
    linked = sm.create_todo(TodoCreate(title="연결", start_date=today, epic_id=4))

    def rows(path):
        conn = sqlite3.connect(path)
        try:
            return conn.execute("SELECT id, title, description, status, created_at, updated_at FROM epics ORDER BY id").fetchall()
        finally:
            conn.close()

    before = rows(database.DB_PATH)
    database.init_database()
    migrated = rows(database.DB_PATH)
    assert [r[3] for r in migrated] == ["시작 전", "완료", "진행중", "반복"]
    assert [r[:3] + r[4:] for r in migrated] == [r[:3] + r[4:] for r in before]
    assert rows(f"{database.DB_PATH}.bak-epic-status") == before
    assert sm.get_todo(linked["id"])["epic_id"] == 4

    backup_path = Path(f"{database.DB_PATH}.bak-epic-status")
    backup_path.unlink()
    database.init_database()
    assert rows(database.DB_PATH) == migrated and not backup_path.exists()

    assert sm.create_epic(EpicCreate(title="새 것"))["id"] == 10
    for bad in ("보류", "진행예정"):
        try:
            with database.get_db_connection() as conn:
                conn.execute("UPDATE epics SET status = ?", (bad,))
            raise AssertionError("DB CHECK가 거부해야 함")
        except sqlite3.IntegrityError:
            pass

# 상위 epic 이관: parent_id 없는 DB를 두 번 초기화
with tempfile.TemporaryDirectory() as tmp:
    database.DB_PATH = Path(tmp, "test.db")
    database.init_database()
    with database.get_db_connection() as conn:
        conn.execute("ALTER TABLE epics DROP COLUMN parent_id")
        conn.execute("INSERT INTO epics (title, description, status, created_at, updated_at) "
                     "VALUES ('e', 'd', '진행중', '2020-01-01 00:00:00', '2020-02-02 00:00:00')")
    linked = sm.create_todo(TodoCreate(title="연결", start_date=today, epic_id=1))

    def dump(path):
        conn = sqlite3.connect(path)
        try:
            return conn.execute("SELECT * FROM epics").fetchall()
        finally:
            conn.close()

    before = dump(database.DB_PATH)
    database.init_database()
    database.init_database()
    assert dump(database.DB_PATH) == [before[0] + (None,)]
    assert dump(f"{database.DB_PATH}.bak-epic-parent") == before
    assert sm.get_todo(linked["id"])["epic_id"] == 1

print("OK")
