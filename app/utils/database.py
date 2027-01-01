import sqlite3
from pathlib import Path
from contextlib import contextmanager
from typing import Optional

# 데이터베이스 파일 경로
DB_DIR = Path(__file__).parent.parent / "data"
DB_DIR.mkdir(exist_ok=True)
DB_PATH = DB_DIR / "assets.db"

@contextmanager
def get_db_connection():
    """데이터베이스 연결 컨텍스트 매니저"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row  # 딕셔너리처럼 접근 가능하게
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def build_update_clause(update_data: dict, touch_updated_at: bool = False) -> tuple[str, list]:
    """update_data 딕셔너리로부터 UPDATE SET 절과 파라미터 리스트 생성"""
    set_parts = [f"{key} = ?" for key in update_data.keys()]
    params = list(update_data.values())
    if touch_updated_at:
        set_parts.append("updated_at = CURRENT_TIMESTAMP")
    return ", ".join(set_parts), params

def resolve_tier_id(cursor, tier_id: Optional[int], sub_category_id: Optional[int], category_id: int) -> Optional[int]:
    """tier_id 미지정 시 sub_category -> category 순으로 기본 tier 조회"""
    if tier_id:
        return tier_id
    if sub_category_id:
        cursor.execute("SELECT tier_id FROM asset_sub_categories WHERE id = ?", (sub_category_id,))
        row = cursor.fetchone()
        if row:
            return row[0]
    cursor.execute("SELECT tier_id FROM asset_categories WHERE id = ?", (category_id,))
    row = cursor.fetchone()
    return row[0] if row else None

TODOS_SCHEMA = """
    CREATE TABLE IF NOT EXISTS todos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        start_date DATE NOT NULL,
        end_date DATE, -- NULL: 열린 할 일, 값 있음: 그 날 완료
        epic_id INTEGER, -- NULL: epic 없음
        color TEXT DEFAULT '#10B981',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
"""

EPICS_SCHEMA = """
    CREATE TABLE epics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        status TEXT NOT NULL DEFAULT '시작 전' CHECK (status IN ('반복', '시작 전', '진행중', '완료')),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        parent_id INTEGER -- NULL: 상위 epic 없음
    )
"""

def migrate_todos_open_end():
    """end_date NOT NULL + is_completed 구조의 todos를 end_date 단일 기준으로 이관 (1회)"""
    with get_db_connection() as conn:
        columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(todos)")}
        if "end_date" not in columns or not columns["end_date"]["notnull"]:
            return

        backup = sqlite3.connect(f"{DB_PATH}.bak-todos")
        try:
            conn.backup(backup)
        finally:
            backup.close()

        # sqlite3는 DDL 앞에 트랜잭션을 자동으로 열지 않는다
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("ALTER TABLE todos RENAME TO todos_old")
        conn.execute(TODOS_SCHEMA)
        conn.execute("""
            INSERT INTO todos (id, title, description, start_date, end_date, color, created_at, updated_at)
            SELECT id, title, description, start_date, CASE WHEN is_completed THEN end_date END, color, created_at, updated_at
            FROM todos_old
        """)
        conn.execute("DROP TABLE todos_old")

def migrate_recurring_to_epics():
    """epics 테이블을 만들며 반복 스케줄을 옮긴다 (1회). 테이블이 있으면 이미 이관된 것"""
    with get_db_connection() as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'epics'").fetchone():
            return

        backup = sqlite3.connect(f"{DB_PATH}.bak-epics")
        try:
            conn.backup(backup)
        finally:
            backup.close()

        conn.execute("BEGIN IMMEDIATE")
        # 새 DB와 방금 재생성한 todos에는 이미 있다
        if "epic_id" not in [row["name"] for row in conn.execute("PRAGMA table_info(todos)")]:
            conn.execute("ALTER TABLE todos ADD COLUMN epic_id INTEGER")
        conn.execute(EPICS_SCHEMA)
        conn.execute("""
            INSERT INTO epics (title, description, status, created_at)
            SELECT title, description, '반복', created_at FROM recurring_schedules ORDER BY id
        """)

def migrate_epic_status():
    """epic 상태 이름을 이관 (1회). CHECK를 바꾸려면 테이블을 다시 만들어야 한다"""
    with get_db_connection() as conn:
        table = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'epics'").fetchone()
        if "진행예정" not in table["sql"]:
            return

        backup = sqlite3.connect(f"{DB_PATH}.bak-epic-status")
        try:
            conn.backup(backup)
        finally:
            backup.close()

        conn.execute("BEGIN IMMEDIATE")
        # 지운 epic의 번호를 다시 쓰지 않도록 AUTOINCREMENT 값을 넘긴다
        seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'epics'").fetchone()
        conn.execute("ALTER TABLE epics RENAME TO epics_old")
        conn.execute(EPICS_SCHEMA)
        conn.execute("""
            INSERT INTO epics (id, title, description, status, created_at, updated_at)
            SELECT id, title, description,
                   CASE status WHEN '진행예정' THEN '시작 전' WHEN '완료됨' THEN '완료' ELSE status END,
                   created_at, updated_at
            FROM epics_old
        """)
        conn.execute("DROP TABLE epics_old")
        if seq:
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'epics'")
            conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('epics', ?)", (seq["seq"],))

def migrate_epic_parent():
    """epics에 상위 epic 열을 붙인다 (1회)"""
    with get_db_connection() as conn:
        if "parent_id" in [row["name"] for row in conn.execute("PRAGMA table_info(epics)")]:
            return

        backup = sqlite3.connect(f"{DB_PATH}.bak-epic-parent")
        try:
            conn.backup(backup)
        finally:
            backup.close()

        conn.execute("ALTER TABLE epics ADD COLUMN parent_id INTEGER")

def init_database():
    """데이터베이스 테이블 생성 및 초기 데이터 삽입"""
    migrate_todos_open_end()
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # 1. asset_classes 테이블
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS asset_classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                description TEXT,
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # 2. asset_categories 테이블
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS asset_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                class_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                display_name TEXT NOT NULL,
                tier_id INTEGER,
                description TEXT,
                is_active BOOLEAN DEFAULT TRUE,
                sort_order INTEGER DEFAULT 0,
                default_budget REAL DEFAULT 0,
                rollover_enabled BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (class_id) REFERENCES asset_classes(id),
                FOREIGN KEY (tier_id) REFERENCES asset_tiers(id),
                UNIQUE(class_id, name)
            )
        """)

        # 마이그레이션: asset_categories 테이블에 tier_id 컬럼 추가
        try:
            cursor.execute("ALTER TABLE asset_categories ADD COLUMN tier_id INTEGER REFERENCES asset_tiers(id)")
            print("Added tier_id column to asset_categories table")
        except sqlite3.OperationalError:
            # 이미 컬럼이 존재하는 경우 무시
            pass
        
        # 3. asset_tiers 테이블
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS asset_tiers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                class_id INTEGER NOT NULL,
                tier_level INTEGER NOT NULL,
                name TEXT NOT NULL,
                display_name TEXT NOT NULL,
                description TEXT,
                is_active BOOLEAN DEFAULT TRUE,
                sort_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (class_id) REFERENCES asset_classes(id),
                UNIQUE(class_id, tier_level),
                UNIQUE(class_id, name)
            )
        """)
        
        # 4. assets 테이블
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                cost REAL NOT NULL,
                class_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                tier_id INTEGER NOT NULL,
                date DATE NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (class_id) REFERENCES asset_classes(id),
                FOREIGN KEY (category_id) REFERENCES asset_categories(id),
                FOREIGN KEY (tier_id) REFERENCES asset_tiers(id)
            )
        """)        
        
        # 등록대기 거래 (네이버페이 메일 등). assets와 분리해 통계에 섞이지 않게 한다.
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pay_no TEXT NOT NULL UNIQUE,
                merchant TEXT NOT NULL,
                cost REAL NOT NULL,
                date DATE NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 계좌 잔액 이력. 알림에 잔액이 없어 직접 입력한 값(manual)에 입출금을 누적한다.
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bank_balance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account TEXT NOT NULL,
                key TEXT UNIQUE,
                kind TEXT NOT NULL,
                amount INTEGER NOT NULL,
                balance INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 반영 완료한 취소 메일 (같은 취소를 매시간 다시 차감하지 않기 위함)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_cancels (
                key TEXT PRIMARY KEY
            )
        """)

        # 7. asset_sub_categories 테이블 (새로 추가)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS asset_sub_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                tier_id INTEGER NOT NULL,
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (category_id) REFERENCES asset_categories(id),
                FOREIGN KEY (tier_id) REFERENCES asset_tiers(id),
                UNIQUE(category_id, name)
            )
        """)

        # 8. asset_budgets 테이블 (월별 예산)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS asset_budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                budget_amount REAL NOT NULL DEFAULT 0,
                rollover_amount REAL NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (category_id) REFERENCES asset_categories(id),
                UNIQUE(category_id, year, month)
            )
        """)

        # 9. recurring_schedules 테이블 (n주 단위 스케줄)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recurring_schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                cycle_weeks INTEGER NOT NULL DEFAULT 1,
                day_of_week INTEGER, -- 0: Mon, 6: Sun
                start_date DATE NOT NULL,
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 10. schedule_logs 테이블 (스케줄 수행 기록)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schedule_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                schedule_id INTEGER NOT NULL,
                cycle_start_date DATE NOT NULL,
                is_completed BOOLEAN DEFAULT FALSE,
                completed_at TIMESTAMP,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (schedule_id) REFERENCES recurring_schedules(id)
            )
        """)

        # 11. long_term_plans 테이블 (기간 일정)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS long_term_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                start_date DATE NOT NULL,
                end_date DATE NOT NULL,
                color TEXT,
                progress INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Add progress column if not exists (migration)
        try:
            cursor.execute("ALTER TABLE long_term_plans ADD COLUMN progress INTEGER DEFAULT 0")
        except sqlite3.OperationalError as e:
            if "duplicate column name" not in str(e).lower():
                raise e

        # 12. todos 테이블 (할일 관리)
        cursor.execute(TODOS_SCHEMA)
        # 13. weekly_schedules 테이블 (주간 타임테이블)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS weekly_schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                day_of_week INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                color TEXT DEFAULT '#4ECDC4',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 마이그레이션: asset_categories 테이블에 default_budget 컬럼 추가
        try:
            cursor.execute("ALTER TABLE asset_categories ADD COLUMN default_budget REAL DEFAULT 0")
            print("Added default_budget column to asset_categories table")
        except sqlite3.OperationalError:
            pass

        # 마이그레이션: asset_categories 테이블에 rollover_enabled 컬럼 추가
        try:
            cursor.execute("ALTER TABLE asset_categories ADD COLUMN rollover_enabled BOOLEAN DEFAULT TRUE")
            print("Added rollover_enabled column to asset_categories table")
        except sqlite3.OperationalError:
            pass


        # assets 테이블에 sub_category_id 컬럼 추가
        try:
            cursor.execute("ALTER TABLE assets ADD COLUMN sub_category_id INTEGER REFERENCES asset_sub_categories(id)")
        except sqlite3.OperationalError:
            pass

        # assets 테이블에 merchant(가맹점명) 컬럼 추가
        try:
            cursor.execute("ALTER TABLE assets ADD COLUMN merchant TEXT")
        except sqlite3.OperationalError:
            pass

        # 14. recurring_payments 테이블 (정기 결제)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recurring_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                cost REAL NOT NULL,
                class_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                sub_category_id INTEGER,
                tier_id INTEGER,
                day_of_month INTEGER NOT NULL CHECK(day_of_month >= 1 AND day_of_month <= 31),
                description TEXT,
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (class_id) REFERENCES asset_classes(id),
                FOREIGN KEY (category_id) REFERENCES asset_categories(id),
                FOREIGN KEY (sub_category_id) REFERENCES asset_sub_categories(id),
                FOREIGN KEY (tier_id) REFERENCES asset_tiers(id)
            )
        """)

        # 15. recurring_payment_logs 테이블 (정기 결제 실행 기록)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recurring_payment_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recurring_payment_id INTEGER NOT NULL,
                executed_date DATE NOT NULL,
                asset_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (recurring_payment_id) REFERENCES recurring_payments(id),
                FOREIGN KEY (asset_id) REFERENCES assets(id),
                UNIQUE(recurring_payment_id, executed_date)
            )
        """)

        # 16. KIS 위탁계좌 스냅샷 (시장별 요약 / 종목별)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS kis_summary (
                date TEXT NOT NULL, market TEXT NOT NULL,
                total_eval REAL, cash REAL, pnl REAL, pchs REAL,
                PRIMARY KEY (date, market)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS kis_holdings (
                date TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL,
                name TEXT, qty REAL, eval_krw REAL,
                PRIMARY KEY (date, market, symbol)
            )
        """)
        for col in ("avg_price", "price", "pnl_rate"):
            try:
                cursor.execute(f"ALTER TABLE kis_holdings ADD COLUMN {col} REAL")
            except sqlite3.OperationalError as e:
                if "duplicate column name" not in str(e).lower():
                    raise

        # 인덱스 생성
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_date ON assets(date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_class ON assets(class_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_category ON assets(category_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_sub_category ON assets(sub_category_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_assets_date_class ON assets(date, class_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_categories_class ON asset_categories(class_id, is_active)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sub_categories_category ON asset_sub_categories(category_id, is_active)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tiers_class ON asset_tiers(class_id, is_active)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_todos_date ON todos(start_date, end_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_weekly_schedules_day ON weekly_schedules(day_of_week)")
     

        # 초기 데이터 삽입 (데이터가 없을 때만)
        cursor.execute("SELECT COUNT(*) FROM asset_classes")
        if cursor.fetchone()[0] == 0:
            insert_initial_data(cursor)
            
        # 데이터 마이그레이션 1: 기존 카테고리에 tier_id 할당 (tier_id가 NULL인 경우)
        cursor.execute("SELECT id, class_id FROM asset_categories WHERE tier_id IS NULL")
        categories_to_update = cursor.fetchall()
        
        if categories_to_update:
            print(f"Migrating {len(categories_to_update)} categories to have tier_id...")
            for cat_id, class_id in categories_to_update:
                # 해당 카테고리의 거래 내역에서 가장 많이 사용된 tier_id 조회
                cursor.execute("""
                    SELECT tier_id, COUNT(*) as count 
                    FROM assets 
                    WHERE category_id = ? 
                    GROUP BY tier_id 
                    ORDER BY count DESC 
                    LIMIT 1
                """, (cat_id,))
                result = cursor.fetchone()
                
                best_tier_id = None
                if result:
                    best_tier_id = result[0]
                else:
                    # 거래 내역이 없으면 해당 클래스의 기본 티어(보통 99: 구분없음) 또는 첫 번째 티어 할당
                    # 99번 티어(구분없음) 찾기
                    cursor.execute("SELECT id FROM asset_tiers WHERE class_id = ? AND tier_level = 99", (class_id,))
                    tier_row = cursor.fetchone()
                    if tier_row:
                        best_tier_id = tier_row[0]
                    else:
                        # 없으면 첫 번째 티어
                        cursor.execute("SELECT id FROM asset_tiers WHERE class_id = ? ORDER BY tier_level ASC LIMIT 1", (class_id,))
                        tier_row = cursor.fetchone()
                        best_tier_id = tier_row[0] if tier_row else None
                
                if best_tier_id:
                    cursor.execute("UPDATE asset_categories SET tier_id = ? WHERE id = ?", (best_tier_id, cat_id))
            print("Migration 1 completed.")

        # 데이터 마이그레이션 2: Sub Category 생성 및 assets 업데이트
        cursor.execute("SELECT COUNT(*) FROM asset_sub_categories")
        if cursor.fetchone()[0] == 0:
            print("Migrating to Sub Categories...")
            cursor.execute("SELECT id, name, tier_id, class_id FROM asset_categories")
            categories = cursor.fetchall()
            
            for cat in categories:
                cat_id, cat_name, tier_id, class_id = cat
                
                final_tier_id = tier_id
                if final_tier_id is None:
                     # tier_id가 없으면 기본값(99: 구분없음) 찾기
                    cursor.execute("SELECT id FROM asset_tiers WHERE class_id = ? AND tier_level = 99", (class_id,))
                    tier_row = cursor.fetchone()
                    if tier_row:
                        final_tier_id = tier_row[0]
                    else:
                        cursor.execute("SELECT id FROM asset_tiers WHERE class_id = ? ORDER BY tier_level ASC LIMIT 1", (class_id,))
                        tier_row = cursor.fetchone()
                        final_tier_id = tier_row[0] if tier_row else None
                
                if final_tier_id:
                    # 기본 서브 카테고리 생성 (이름: '일반')
                    cursor.execute("""
                        INSERT INTO asset_sub_categories (category_id, name, tier_id)
                        VALUES (?, ?, ?)
                    """, (cat_id, '일반', final_tier_id))
                    sub_cat_id = cursor.lastrowid
                    
                    # 해당 카테고리의 assets 업데이트
                    cursor.execute("""
                        UPDATE assets 
                        SET sub_category_id = ? 
                        WHERE category_id = ? AND sub_category_id IS NULL
                    """, (sub_cat_id, cat_id))
            print("Sub Category Migration completed.")

        conn.commit()

        print("Database initialized successfully!")

    # 테이블 생성이 커밋된 뒤에 이관
    migrate_recurring_to_epics()
    migrate_epic_status()
    migrate_epic_parent()

def insert_initial_data(cursor):
    """초기 데이터 삽입"""
    
    # 1. Asset Classes
    classes = [
        ('spend', '지출', '지출 관련 거래'),
        ('earn', '수익', '수익 관련 거래'),
        ('save', '저축', '저축 관련 거래')
    ]
    cursor.executemany(
        "INSERT INTO asset_classes (name, display_name, description) VALUES (?, ?, ?)",
        classes
    )
    
    # class_id 가져오기
    cursor.execute("SELECT id, name FROM asset_classes")
    class_ids = {row[1]: row[0] for row in cursor.fetchall()}
    
    # 2. Asset Categories
    categories = [
        # 지출 카테고리
        (class_ids['spend'], 'utilities', '관리비/공과금', '전기, 가스, 수도 등', 1),
        (class_ids['spend'], 'rent', '월세', '주거비', 2),
        (class_ids['spend'], 'food', '식비', '식사, 식료품', 3),
        (class_ids['spend'], 'transportation', '교통', '차량, 대중교통', 4),
        (class_ids['spend'], 'cafe', '카페', '커피, 음료', 5),
        (class_ids['spend'], 'game', '게임', '게임 관련 지출', 6),
        (class_ids['spend'], 'etc', '기타', '기타 지출', 99),
        # 수익 카테고리
        (class_ids['earn'], 'salary', '월급', '정기 급여', 1),
        (class_ids['earn'], 'bonus', '보너스', '성과급, 상여금', 2),
        (class_ids['earn'], 'side_income', '부수익', '부업, 알바', 3),
        (class_ids['earn'], 'etc', '기타', '기타 수익', 99),
        # 저축 카테고리
        (class_ids['save'], 'saving', '일반저축', '정기/자유 저축', 1),
        (class_ids['save'], 'investment', '투자', '주식, 펀드 등', 2),
        (class_ids['save'], 'etc', '기타', '기타 저축', 99),
    ]
    cursor.executemany(
        """INSERT INTO asset_categories 
           (class_id, name, display_name, description, sort_order) 
           VALUES (?, ?, ?, ?, ?)""",
        categories
    )
    
    # 3. Asset Tiers
    tiers = [
        # 지출 티어
        (class_ids['spend'], 0, 'fixed', '고정비', '월/년단위 무조건 쓰게되는 돈 (월세, 관리비 등)', 0),
        (class_ids['spend'], 1, 'essential', '필수비', '거의 필수적으로 쓰이는 돈 (밥값, 교통비 등)', 1),
        (class_ids['spend'], 2, 'leisure', '여가비', '여가생활비 (친구만나는돈, 카페 등)', 2),
        (class_ids['spend'], 3, 'hobby', '취미비', '취미생활비 (배드민턴, 모각코 커피 등)', 3),
        (class_ids['spend'], 99, 'unclassified', '구분없음', '기본값', 99),
        # 수익 티어
        (class_ids['earn'], 0, 'regular', '정기수익', '월 정기적으로 들어오는 수익 (월급)', 0),
        (class_ids['earn'], 1, 'bonus', '특수수익', '비정기적 추가 수익 (성과급, 보너스 등)', 1),
        (class_ids['earn'], 2, 'side', '부수익', '부업, 알바 등의 수익', 2),
        (class_ids['earn'], 99, 'unclassified', '구분없음', '기본값', 99),
        # 저축 티어
        (class_ids['save'], 0, 'regular_saving', '정기저축', '매월 고정으로 저축하는 금액', 0),
        (class_ids['save'], 1, 'emergency_fund', '비상금', '비상상황 대비 저축', 1),
        (class_ids['save'], 2, 'goal_saving', '목표저축', '특정 목표를 위한 저축 (여행, 물건 구매 등)', 2),
        (class_ids['save'], 3, 'investment', '투자', '장기 투자 목적의 저축', 3),
        (class_ids['save'], 99, 'unclassified', '구분없음', '기본값', 99),
    ]
    cursor.executemany(
        """INSERT INTO asset_tiers 
           (class_id, tier_level, name, display_name, description, sort_order) 
           VALUES (?, ?, ?, ?, ?, ?)""",
        tiers
    )
    
    print("Initial data inserted successfully!")

def _self_check():
    clause, params = build_update_clause({"name": "a", "cost": 5})
    assert clause == "name = ?, cost = ?" and params == ["a", 5]
    clause, params = build_update_clause({"name": "a"}, touch_updated_at=True)
    assert clause == "name = ?, updated_at = CURRENT_TIMESTAMP" and params == ["a"]
    print("database self-check passed")


# 앱 시작 시 데이터베이스 초기화
if __name__ == "__main__":
    _self_check()
    init_database()
