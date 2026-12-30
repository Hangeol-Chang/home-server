import os
import json
import requests
from datetime import datetime, date, timedelta
import calendar
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from utils.database import get_db_connection, resolve_tier_id
from modules.naverpay_checker import check_naverpay
from modules.kis_client import refresh_tokens as kis_refresh_tokens, snapshot as kis_snapshot


def _prev_month(year: int, month: int) -> tuple:
    """주어진 연/월의 이전 달을 반환합니다."""
    if month == 1:
        return year - 1, 12
    return year, month - 1


# ── 통계 헬퍼 ──────────────────────────────────────────────────────────────

def get_period_statistics(start_date: str, end_date: str) -> dict:
    """지정 날짜 범위의 재무 통계를 반환합니다."""
    with get_db_connection() as conn:
        cursor = conn.cursor()

        def _sum(class_name):
            cursor.execute("""
                SELECT COALESCE(SUM(a.cost), 0)
                FROM assets a JOIN asset_classes ac ON a.class_id = ac.id
                WHERE ac.name = ? AND a.date BETWEEN ? AND ?
            """, (class_name, start_date, end_date))
            return cursor.fetchone()[0]

        spend_total = _sum('spend')
        earn_total  = _sum('earn')
        save_total  = _sum('save')

        cursor.execute("""
            SELECT ac_cat.display_name, COALESCE(SUM(a.cost), 0) as total
            FROM assets a
            JOIN asset_classes ac       ON a.class_id    = ac.id
            JOIN asset_categories ac_cat ON a.category_id = ac_cat.id
            WHERE ac.name = 'spend' AND a.date BETWEEN ? AND ?
            GROUP BY ac_cat.id
            ORDER BY total DESC
        """, (start_date, end_date))
        categories = [{"name": row[0], "total": row[1]} for row in cursor.fetchall()]

        return {
            "earn_total":  earn_total,
            "spend_total": spend_total,
            "save_total":  save_total,
            "balance":     earn_total - spend_total - save_total,
            "categories":  categories,
        }


# ── Discord 전송 헬퍼 ───────────────────────────────────────────────────────

def _send_discord_chunked(webhook_url: str, content: str, username: str = "AI 재무비서"):
    """Discord 2000자 제한을 고려해 분할 전송합니다."""
    MAX_LEN = 1900
    if not content.strip():
        return

    chunks, buf = [], ""
    for line in content.split("\n"):
        candidate = (buf + "\n" + line) if buf else line
        if len(candidate) > MAX_LEN:
            if buf:
                chunks.append(buf)
            buf = line
        else:
            buf = candidate
    if buf:
        chunks.append(buf)

    for chunk in chunks:
        res = requests.post(webhook_url, json={"username": username, "content": chunk.strip()})
        res.raise_for_status()


def _send_discord_image(webhook_url: str, image_bytes: bytes, filename: str,
                         content: str = "", username: str = "AI 재무비서"):
    """생성된 이미지를 Discord에 첨부파일로 전송합니다."""
    if not image_bytes:
        return
    payload = {"username": username, "content": content}
    files = {"file": (filename, image_bytes, "image/png")}
    res = requests.post(webhook_url, data={"payload_json": json.dumps(payload)}, files=files)
    res.raise_for_status()


# ── 카테고리별 지출 비교 차트 ───────────────────────────────────────────────

def _setup_korean_font():
    """한글 폰트를 matplotlib에 적용합니다. 시스템 폰트가 없으면 번들 폰트(app/assets/fonts)를 사용합니다."""
    import matplotlib.font_manager as fm
    import matplotlib.pyplot as plt

    bundled = os.path.join(os.path.dirname(__file__), "..", "assets", "fonts", "NanumGothic-Regular.ttf")
    if os.path.exists(bundled):
        fm.fontManager.addfont(bundled)

    candidates = ["NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "Malgun Gothic", "AppleGothic"]
    available = {f.name for f in fm.fontManager.ttflist}
    for name in candidates:
        if name in available:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


def _generate_category_chart(this_map: dict, last_map: dict,
                              year: int, month: int, prev_year: int, prev_month: int,
                              top_n: int = 10):
    """이번 달 vs 저번 달 카테고리별 지출 비교 막대그래프를 PNG bytes로 생성합니다."""
    names = sorted(set(this_map) | set(last_map), key=lambda n: this_map.get(n, 0), reverse=True)[:top_n]
    if not names:
        return None
    names = names[::-1]  # 그래프에서 위쪽에 지출 큰 항목이 오도록

    import io
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _setup_korean_font()

    this_vals = [this_map.get(n, 0) for n in names]
    last_vals = [last_map.get(n, 0) for n in names]

    bar_h = 0.35
    positions = range(len(names))

    fig, ax = plt.subplots(figsize=(8, max(3, 0.5 * len(names) + 1.2)), dpi=150)
    fig.patch.set_facecolor("#fcfcfb")
    ax.set_facecolor("#fcfcfb")

    ax.barh([p + bar_h / 2 for p in positions], this_vals, height=bar_h,
            color="#2a78d6", label=f"{year}년 {month}월")
    ax.barh([p - bar_h / 2 for p in positions], last_vals, height=bar_h,
            color="#eb6834", label=f"{prev_year}년 {prev_month}월")

    ax.set_yticks(list(positions))
    ax.set_yticklabels(names, fontsize=10, color="#0b0b0b")
    ax.set_xlabel("지출 금액 (원)", color="#52514e")
    ax.tick_params(axis="x", colors="#52514e")
    ax.xaxis.set_major_formatter(lambda x, _: f"{x:,.0f}")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#d8d7d0")
    ax.spines["bottom"].set_color("#d8d7d0")
    ax.set_title("카테고리별 지출 비교 (전월 대비)", color="#0b0b0b", fontsize=13, fontweight="bold", pad=12)
    ax.legend(loc="lower right", frameon=False, fontsize=9)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


# ── LLM 리포트 생성 ────────────────────────────────────────────────────────

def _call_llm(prompt: str, period_label: str) -> str:
    import re
    from modules.llm_client import chat_sync
    messages = [
        {
            "role": "system",
            "content": (
                "You are a concise financial advisor. "
                "Respond ONLY with the final report in Korean. "
                "Do NOT show reasoning, thinking steps, or draft process. "
                "Output only the finished message."
            )
        },
        {"role": "user", "content": prompt},
    ]
    print(f"[Report] Requesting {period_label} report from LLM...")
    result = chat_sync(messages)
    content = result.message.content or ""
    # thinking 채널 제거 (남아있는 경우 대비)
    content = re.sub(r"<\|channel>.*?<channel\|>", "", content, flags=re.DOTALL)
    # 태그 없이 사고 과정이 노출된 경우: 첫 번째 이모지 헤더 이전 텍스트 제거
    # (실제 리포트는 항상 이모지로 시작하도록 프롬프트를 구성함)
    emoji_header = re.search(r"(?m)^[📊📅💰📉📈🗓]", content)
    if emoji_header:
        content = content[emoji_header.start():]
    return content.strip()


def generate_monthly_report(year: int, month: int, send_discord: bool = True) -> str:
    """
    월간 재무 리포트를 생성합니다.
    생성된 내용을 반환하고, send_discord=True 이면 Discord에도 전송합니다.
    """
    start = f"{year}-{month:02d}-01"
    last_day = calendar.monthrange(year, month)[1]
    end = f"{year}-{month:02d}-{last_day:02d}"

    prev_year, prev_month = _prev_month(year, month)
    prev_last_day = calendar.monthrange(prev_year, prev_month)[1]
    prev_start = f"{prev_year}-{prev_month:02d}-01"
    prev_end = f"{prev_year}-{prev_month:02d}-{prev_last_day:02d}"

    stats = get_period_statistics(start, end)
    prev_stats = get_period_statistics(prev_start, prev_end)

    this_map = {c["name"]: c["total"] for c in stats["categories"]}
    last_map = {c["name"]: c["total"] for c in prev_stats["categories"]}

    cats_text = "\n".join(
        f"  - {c['name']}: {c['total']:,.0f}원 (전월 {last_map.get(c['name'], 0):,.0f}원, "
        f"증감 {c['total'] - last_map.get(c['name'], 0):+,.0f}원)"
        for c in stats["categories"]
    ) or "  (데이터 없음)"

    spend_diff = stats["spend_total"] - prev_stats["spend_total"]
    spend_diff_pct = (spend_diff / prev_stats["spend_total"] * 100) if prev_stats["spend_total"] else None
    comparison_text = f"전월({prev_year}년 {prev_month}월) 총 지출: {prev_stats['spend_total']:,.0f}원, 증감 {spend_diff:+,.0f}원"
    if spend_diff_pct is not None:
        comparison_text += f" ({spend_diff_pct:+.1f}%)"

    prompt = f"""아래 데이터를 바탕으로 {year}년 {month}월 월간 지출 리포트를 Discord 메시지로 작성하세요.

작성 규칙:
- 지출 항목만 다룰 것. 수입·저축·응원·격려 문구는 포함하지 말 것.
- 총 지출액과 카테고리별 금액·비중을 명시할 것
- 저번 달의 지출과 비교하여 증감 추이를 언급할 것
- 지출 패턴에서 눈에 띄는 점(비중이 큰 항목, 이례적 지출 등)을 간략히 분석할 것
- 이모지와 마크다운 사용, 600자 이내

데이터:
총 지출: {stats['spend_total']:,.0f}원
카테고리별 지출 (전월 대비):
{cats_text}

전월 비교:
{comparison_text}"""

    try:
        content = _call_llm(prompt, f"{year}-{month:02d} 월간")
    except Exception as e:
        print(f"[Report] LLM Error: {e}")
        content = f"⚠️ 월간 리포트를 생성하는 중 오류가 발생했습니다.\n```{e}```"

    if send_discord:
        webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        if webhook_url:
            try:
                _send_discord_chunked(webhook_url, content)
                print("[Report] Monthly report sent to Discord.")
            except Exception as e:
                print(f"[Report] Discord send error: {e}")

            try:
                chart_bytes = _generate_category_chart(this_map, last_map, year, month, prev_year, prev_month)
                if chart_bytes:
                    _send_discord_image(
                        webhook_url, chart_bytes,
                        filename=f"spend_{year}{month:02d}.png"
                    )
                    print("[Report] Category chart sent to Discord.")
            except Exception as e:
                print(f"[Report] Chart generation/send error: {e}")
        else:
            print("[Report] DISCORD_WEBHOOK_URL not set, skipping Discord send.")

    return content


def generate_weekly_report(week_start: str, week_end: str, send_discord: bool = True) -> str:
    """
    주간 재무 리포트를 생성합니다.
    week_start / week_end: 'YYYY-MM-DD' 형식
    """
    stats = get_period_statistics(week_start, week_end)
    cats_text = "\n".join(
        f"  - {c['name']}: {c['total']:,.0f}원" for c in stats["categories"]
    ) or "  (데이터 없음)"

    prompt = f"""아래 데이터를 바탕으로 {week_start}~{week_end} 주간 지출 리포트를 Discord 메시지로 작성하세요.

작성 규칙:
- 지출 항목만 다룰 것. 수입·저축·응원·격려 문구는 포함하지 말 것.
- 총 지출액과 카테고리별 금액·비중을 명시할 것
- 지출 패턴에서 눈에 띄는 점(비중이 큰 항목, 이례적 지출 등)을 간략히 분석할 것
- 이모지와 마크다운 사용, 400자 이내

데이터:
총 지출: {stats['spend_total']:,.0f}원
카테고리별 지출:
{cats_text}"""

    try:
        content = _call_llm(prompt, f"{week_start}~{week_end} 주간")
    except Exception as e:
        print(f"[Report] LLM Error: {e}")
        content = f"⚠️ 주간 리포트를 생성하는 중 오류가 발생했습니다.\n```{e}```"

    if send_discord:
        webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        if webhook_url:
            try:
                _send_discord_chunked(webhook_url, content, username="AI 재무비서 (주간)")
                print("[Report] Weekly report sent to Discord.")
            except Exception as e:
                print(f"[Report] Discord send error: {e}")
        else:
            print("[Report] DISCORD_WEBHOOK_URL not set, skipping Discord send.")

    return content


def _merchant_data(cursor, user_prompt: str):
    """요청에 거래처명이 있으면 해당 지출만 코드에서 집계해 (키워드, 텍스트)로 반환합니다. 없으면 None."""
    import re
    cursor.execute("""
        SELECT a.date, a.name, a.cost, COALESCE(a.description, '') FROM assets a
        JOIN asset_classes ac ON a.class_id = ac.id
        WHERE ac.name = 'spend' ORDER BY a.date
    """)
    rows = [tuple(r) for r in cursor.fetchall()]
    squash = lambda t: "".join(t.split())

    # 따옴표로 지정한 이름 우선, 없으면 거래명/설명에 쓰인 단어(3자 이상)가 요청에 있는지 확인
    keywords = {squash(k) for k in re.findall(r"""["'“‘]([^"'“”‘’]{2,})["'”’]""", user_prompt)}
    if not keywords:
        cursor.execute("SELECT display_name FROM asset_categories UNION SELECT name FROM asset_sub_categories")
        generic = {r[0] for r in cursor.fetchall()} | {"보고서", "분기별", "정기결제", "자동등록"}
        words = {w for r in rows for w in f"{r[1]} {r[3]}".split() if len(w) >= 3}
        keywords = {w for w in words - generic if w in squash(user_prompt)}

    hits = [r for r in rows if any(k in squash(r[1]) or k in squash(r[3]) for k in keywords)]
    if not hits:
        return None

    def table(title, key):
        sums = {}
        for d, _, cost, _ in hits:
            cnt, total = sums.get(key(d), (0, 0))
            sums[key(d)] = (cnt + 1, total + cost)
        return f"[{title}]\n" + "\n".join(f"{k}: {c}건 {t:,.0f}원" for k, (c, t) in sums.items())

    text = "\n\n".join([
        f"전체 기간 {hits[0][0]} ~ {hits[-1][0]}: {len(hits)}건 {sum(r[2] for r in hits):,.0f}원",
        table("연도별", lambda d: d[:4]),
        table("분기별", lambda d: f"{d[:4]}년 {(int(d[5:7]) + 2) // 3}분기"),
        table("월별", lambda d: d[:7]),
    ])
    return ", ".join(sorted(keywords)), text


def generate_custom_report(user_prompt: str, send_discord: bool = True) -> str:
    """사용자 정의 프롬프트로 분석합니다. 거래처명이 있으면 그 거래만, 없으면 최근 6개월 합계를 씁니다."""
    from datetime import date
    import calendar as _calendar

    today = date.today()
    start_month = today.month - 6
    start_year = today.year
    if start_month <= 0:
        start_month += 12
        start_year -= 1
    start_date = f"{start_year}-{start_month:02d}-01"
    end_date = today.isoformat()

    with get_db_connection() as conn:
        cursor = conn.cursor()
        # 원본 거래를 그대로 넣으면 ~10k 토큰이 되어 n_ctx 확장(재로드 2회) → CPU 추론 지연/OOM으로 응답이 오지 않음.
        # 월×유형×카테고리×세부카테고리 합계로 압축해 프롬프트를 수천 토큰 이내로 유지한다.
        cursor.execute("""
            SELECT substr(a.date, 1, 7) as month, ac.name as class_name,
                   ac_cat.display_name as category,
                   COALESCE(ac_sub.name, '') as sub_category,
                   COUNT(*) as cnt, SUM(a.cost) as total
            FROM assets a
            JOIN asset_classes ac ON a.class_id = ac.id
            JOIN asset_categories ac_cat ON a.category_id = ac_cat.id
            LEFT JOIN asset_sub_categories ac_sub ON a.sub_category_id = ac_sub.id
            WHERE a.date BETWEEN ? AND ?
            GROUP BY month, ac.name, ac_cat.id, ac_sub.id
            ORDER BY month DESC, total DESC
        """, (start_date, end_date))
        rows = cursor.fetchall()
        merchant = _merchant_data(cursor, user_prompt)

    if not rows and not merchant:
        return "⚠️ 분석할 거래 데이터가 없습니다."

    type_label = {'spend': '지출', 'earn': '수입', 'save': '저축'}
    lines = []
    for r in rows:
        r = dict(r)
        sub = f">{r['sub_category']}" if r['sub_category'] else ""
        lines.append(
            f"{r['month']}|{type_label.get(r['class_name'], r['class_name'])}|"
            f"{r['category']}{sub}|{r['cnt']}건|{r['total']:,.0f}원"
        )
    data_text = "\n".join(lines)

    prompt = f"""아래는 {start_date} ~ {end_date} 월별 거래 합계입니다. 이 데이터로 다음 요청을 분석해 주세요.

요청: {user_prompt}

월별 합계 (월|유형|카테고리|건수|금액):
{data_text}

규칙: Discord 메시지 형식(마크다운+이모지), 한국어, 500자 이내"""

    if merchant:
        prompt = f"""아래는 '{merchant[0]}' 관련 지출만 골라 미리 집계한 결과입니다. 이 데이터로 다음 요청을 분석해 주세요.

요청: {user_prompt}

{merchant[1]}

규칙: 금액과 건수는 위 값을 그대로 옮기고 다시 계산하지 말 것. 없는 내용을 지어내지 말 것. Discord 메시지 형식(마크다운+이모지), 한국어, 500자 이내"""

    try:
        content = _call_llm(prompt, "커스텀")
        if not content:
            content = "⚠️ LLM이 빈 응답을 반환했습니다."
    except Exception as e:
        print(f"[Report] LLM Error: {e}")
        content = f"⚠️ 분석 중 오류가 발생했습니다.\n```{e}```"

    if send_discord:
        webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        if webhook_url:
            try:
                _send_discord_chunked(webhook_url, content, username="AI 재무비서 (커스텀)")
                print("[Report] Custom report sent to Discord.")
            except Exception as e:
                print(f"[Report] Discord send error: {e}")

    return content


# ── 스케줄러용 래퍼 ────────────────────────────────────────────────────────

def send_monthly_report_to_discord():
    """매월 말일 자동 실행용. 이번 달 리포트를 Discord로 전송합니다."""
    now = datetime.now()
    generate_monthly_report(now.year, now.month, send_discord=True)


# ── 정기결제 자동 처리 ─────────────────────────────────────────────────────

def process_recurring_payments():
    """
    매일 KST 정오(12:00)에 실행.
    오늘 날짜가 정기 결제일인 항목을 자동으로 assets에 등록하고 Discord로 알림 전송.
    월말(28~31일) 처리: 해당 월에 그 날이 없으면 말일에 실행.
    """
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    kst_today = (datetime.utcnow() + timedelta(hours=9)).date()

    year  = kst_today.year
    month = kst_today.month
    day   = kst_today.day
    last_day_of_month = calendar.monthrange(year, month)[1]

    print(f"[RecurringPayment] Checking recurring payments for KST date: {kst_today}")

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                SELECT rp.id, rp.name, rp.cost, rp.class_id, rp.category_id,
                       rp.sub_category_id, rp.tier_id, rp.day_of_month, rp.description
                FROM recurring_payments rp
                WHERE rp.is_active = TRUE
                  AND (
                      rp.day_of_month = ?
                      OR (rp.day_of_month > ? AND ? = ?)
                  )
            """, (day, last_day_of_month, day, last_day_of_month))

            payments = cursor.fetchall()

            if not payments:
                print(f"[RecurringPayment] No recurring payments scheduled for today ({kst_today}).")
                return

            executed = []

            for p in payments:
                p = dict(p)
                payment_id = p['id']
                executed_date_str = kst_today.isoformat()

                cursor.execute("""
                    SELECT id FROM recurring_payment_logs
                    WHERE recurring_payment_id = ? AND executed_date = ?
                """, (payment_id, executed_date_str))
                if cursor.fetchone():
                    print(f"[RecurringPayment] Already executed today: {p['name']} (id={payment_id})")
                    continue

                tier_id = resolve_tier_id(cursor, p['tier_id'], p['sub_category_id'], p['category_id'])

                cursor.execute("""
                    INSERT INTO assets (name, cost, class_id, category_id, sub_category_id, tier_id, date, description)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    p['name'], p['cost'], p['class_id'], p['category_id'],
                    p['sub_category_id'], tier_id, executed_date_str,
                    p['description'] or "정기결제 자동등록"
                ))
                asset_id = cursor.lastrowid

                cursor.execute("""
                    INSERT INTO recurring_payment_logs (recurring_payment_id, executed_date, asset_id)
                    VALUES (?, ?, ?)
                """, (payment_id, executed_date_str, asset_id))

                executed.append(p)
                print(f"[RecurringPayment] Registered: {p['name']} / {p['cost']:,.0f}원 (asset_id={asset_id})")

        if executed and webhook_url:
            lines = [f"💳 **정기결제 자동등록** ({kst_today.strftime('%Y-%m-%d')})\n"]
            total = 0
            for p in executed:
                lines.append(f"• **{p['name']}** — {p['cost']:,.0f}원")
                total += p['cost']
            lines.append(f"\n💰 합계: **{total:,.0f}원**")
            try:
                res = requests.post(webhook_url, json={"username": "자산관리봇", "content": "\n".join(lines)})
                res.raise_for_status()
                print(f"[RecurringPayment] Discord notification sent ({len(executed)} items).")
            except Exception as e:
                print(f"[RecurringPayment] Discord notification failed: {e}")

    except Exception as e:
        print(f"[RecurringPayment] Error: {e}")


# ── 스케줄러 초기화 ────────────────────────────────────────────────────────

def init_scheduler():
    scheduler = BackgroundScheduler()

    scheduler.add_job(
        send_monthly_report_to_discord,
        trigger='cron',
        day='last',
        hour=23,
        minute=50,
        id='monthly_discord_report'
    )

    scheduler.add_job(
        process_recurring_payments,
        trigger=CronTrigger(hour=3, minute=0, timezone='UTC'),
        id='recurring_payment_processor',
        replace_existing=True
    )

    scheduler.add_job(
        check_naverpay,
        trigger=CronTrigger(minute=10, timezone='Asia/Seoul'),  # 매시간 10분
        id='naverpay_checker',
        replace_existing=True
    )

    # KIS 스냅샷: 국내 마감(15:30 KST) +20분, 해외 마감(16:00 ET) +30분. 서버 TZ는 UTC라 명시
    # KIS 토큰 2개는 첫 스냅샷 직전에 함께 발급 (24h 유효 → 다음날 새벽 해외 스냅샷까지 커버)
    scheduler.add_job(
        kis_refresh_tokens,
        trigger=CronTrigger(day_of_week='mon-fri', hour=15, minute=45, timezone='Asia/Seoul'),
        id='kis_token_refresh', replace_existing=True
    )
    scheduler.add_job(
        kis_snapshot, args=['KR'],
        trigger=CronTrigger(day_of_week='mon-fri', hour=15, minute=50, timezone='Asia/Seoul'),
        id='kis_snapshot_kr', replace_existing=True
    )
    for mk in ('PN', 'CMA', 'ISA', 'IRP'):  # 연금(22)·CMA(21)·ISA·IRP: 국내와 같은 시각
        scheduler.add_job(
            kis_snapshot, args=[mk],
            trigger=CronTrigger(day_of_week='mon-fri', hour=15, minute=55, timezone='Asia/Seoul'),
            id=f'kis_snapshot_{mk.lower()}', replace_existing=True
        )
    scheduler.add_job(
        kis_snapshot, args=['US'],
        trigger=CronTrigger(day_of_week='mon-fri', hour=16, minute=30, timezone='America/New_York'),
        id='kis_snapshot_us', replace_existing=True
    )

    scheduler.start()
    print("[Report] Monthly report scheduler initialized.")
    print("[RecurringPayment] Recurring payment scheduler initialized (KST 12:00 daily).")
