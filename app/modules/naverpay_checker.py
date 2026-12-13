import os
import re
import imaplib
import email
from datetime import datetime, timedelta, timezone
import requests
from utils.database import get_db_connection

SENDER = "naverpayadmin_noreply@navercorp.com"
FOLDER = '"&zK2tbAC3rLDIHA-"'  # "청구·결제" (IMAP modified UTF-7), 네이버 메일 규칙으로 분류됨
KST = timezone(timedelta(hours=9))


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _num(x: str) -> int:
    return int(x.replace(",", ""))


def parse_naverpay(html: str):
    """네이버페이 결제 메일 → {merchant, cost, date(YYYY-MM-DD), pay_no} (실패 시 None)
    형식 3종: 오프라인 간편결제(가맹점명), 온라인 결제(결제처), 스마트스토어 주문(주문번호)"""
    t = _text(html)
    d = re.search(r"(?:결제일자|주문일자)\s+(\d{4})\.(\d{2})\.(\d{2})", t)
    if not d:
        return None
    date = f"{d.group(1)}-{d.group(2)}-{d.group(3)}"
    m = re.search(r"가맹점명\s+(.+?)\s+총 결제 금액\s+([\d,]+)\s*원", t)
    if m:  # 오프라인
        n = re.search(r"결제번호\s+(\w+)", t)
        return {"merchant": m.group(1).strip(), "cost": _num(m.group(2)), "date": date, "pay_no": n.group(1) if n else ""}
    m = re.search(r"결제번호\s+(\w+).*?결제처\s+(.+?)\s+상품정보.*?최종결제금액\s+([\d,]+)\s*원", t)
    if m:  # 온라인 결제
        return {"merchant": m.group(2).strip(), "cost": _num(m.group(3)), "date": date, "pay_no": m.group(1)}
    m = re.search(r"주문번호\s+(\d+)\s.*?결제상세\s+주문금액\s+([\d,]+)\s*원.*?주문상품\s+(.+?)(?:\s+옵션\s*:|\s+주문금액)", t)
    if m:  # 스마트스토어 주문: 상품명을 가맹점명 대신 사용
        return {"merchant": m.group(3).strip()[:40], "cost": _num(m.group(2)), "date": date, "pay_no": m.group(1)}
    return None


def parse_cancel(html: str):
    """결제 취소 메일 → {pay_no, amount, key} (실패 시 None). key는 같은 취소 메일의 중복 반영 방지용"""
    t = _text(html)
    n = re.search(r"결제번호\s+(\w+)", t)
    a = re.search(r"(?:환불금액 합계|최종취소금액)\s+([\d,]+)\s*원", t)
    w = re.search(r"(?:취소요청일자|취소일자)\s+(\d{4}\.\d{2}\.\d{2}(?: \d{2}:\d{2})?)", t)
    if not (n and a and w):
        return None
    return {"pay_no": n.group(1), "amount": _num(a.group(1)), "key": f"{n.group(1)}:{_num(a.group(1))}:{w.group(1)}"}


def fetch_mails(since_day, before_day=None):
    """since_day(포함)~before_day(미포함, 기본 +1일) KST에 온 네이버페이 메일 → (결제 목록, 취소 목록)"""
    before_day = before_day or since_day + timedelta(days=1)
    payments, cancels = [], []
    imap = imaplib.IMAP4_SSL("imap.naver.com", 993)
    try:
        imap.login(os.getenv("NAVER_EMAIL_ADDRESS"), os.getenv("NAVER_EMAIL_PASSWORD"))
        imap.select(FOLDER, readonly=True)  # 읽음 상태 변경 방지
        _, data = imap.search(None, "FROM", SENDER, "SINCE", since_day.strftime("%d-%b-%Y"),
                              "BEFORE", before_day.strftime("%d-%b-%Y"))
        for uid in data[0].split():
            _, msg_data = imap.fetch(uid, "(BODY.PEEK[])")
            msg = email.message_from_bytes(msg_data[0][1])
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    html = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                    c = parse_cancel(html)
                    p = None if c else parse_naverpay(html)
                    if c:
                        cancels.append(c)
                    elif p:
                        payments.append(p)
                    # 구매확정·배송 안내 등 결제와 무관한 메일은 조용히 건너뜀
                    break
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    return payments, cancels


def register_pending(payments: list) -> list:
    """결제 목록을 등록대기로 저장. assets에 (날짜+금액) 일치가 있거나 이미 있는 pay_no는 건너뜀. 새로 저장된 건 반환"""
    added = []
    with get_db_connection() as conn:
        cur = conn.cursor()
        for p in payments:
            if not p["pay_no"]:
                continue
            cur.execute("SELECT 1 FROM assets WHERE date = ? AND cost = ? LIMIT 1", (p["date"], p["cost"]))
            if cur.fetchone():
                continue
            cur.execute(
                "INSERT OR IGNORE INTO pending_transactions (pay_no, merchant, cost, date) VALUES (?, ?, ?, ?)",
                (p["pay_no"], p["merchant"], p["cost"], p["date"]),
            )
            if cur.rowcount:
                added.append(p)
    return added


def apply_cancels(cancels: list) -> int:
    """취소 메일을 대기 건에 반영: 금액만큼 차감, 0 이하면 dismissed. 같은 취소는 한 번만. 반영된 수 반환"""
    n = 0
    with get_db_connection() as conn:
        cur = conn.cursor()
        for c in cancels:
            cur.execute("INSERT OR IGNORE INTO pending_cancels (key) VALUES (?)", (c["key"],))
            if not cur.rowcount:
                continue
            cur.execute(
                "UPDATE pending_transactions SET status = CASE WHEN cost - ? <= 0 THEN 'dismissed' ELSE status END, "
                "cost = cost - ? WHERE pay_no = ? AND status = 'pending'",
                (c["amount"], c["amount"], c["pay_no"]),
            )
            n += cur.rowcount
    return n


def check_naverpay():
    """어제·오늘 네이버페이 결제 메일을 등록대기로 저장하고, 새로 들어간 건을 Discord로 알림"""
    try:
        today = datetime.now(KST).date()
        payments, cancels = fetch_mails(today - timedelta(days=1), today + timedelta(days=1))
        added = register_pending(payments)
        canceled = apply_cancels(cancels)
        added = [p for p in added if not any(c["pay_no"] == p["pay_no"] and c["amount"] >= p["cost"] for c in cancels)]  # 이미 전액 취소된 건은 알림 제외
        print(f"[NaverPay] 결제 {len(payments)}건, 신규 등록대기 {len(added)}건, 취소 반영 {canceled}건")

        webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        if added and webhook:
            lines = ["🧾 **네이버페이 등록대기 결제**\n"]
            lines += [f"• **{p['merchant']}** — {p['cost']:,}원 ({p['date']})" for p in added]
            requests.post(webhook, json={"username": "자산관리봇", "content": "\n".join(lines)}).raise_for_status()
    except Exception as e:
        print(f"[NaverPay] Error: {e}")


if __name__ == "__main__":
    # 파서 self-check (실제 메일 구조 축약본)
    sample = """<td>가맹점명</td><td> 주식회사 자광건설 </td><td>총 결제 금액</td>
    <td><span>4,500</span>원</td> 결제번호 <a>20261031NP1840740991</a> 결제일자 </td><td> 2026.10.31 15:36"""
    assert parse_naverpay(sample) == {"merchant": "주식회사 자광건설", "cost": 4500,
                                      "date": "2026-10-31", "pay_no": "20261031NP1840740991"}

    # 온라인 결제 / 스마트스토어 주문 / 취소 파서
    online = "결제번호 20261104NP1902740310 결제일자 2026.11.04 결제처 주식회사 레벨13 상품정보 어깨보정 오버.. 결제상세 카드 120,000원 주문금액 120,000 원 최종결제금액 120,000 원"
    assert parse_naverpay(online) == {"merchant": "주식회사 레벨13", "cost": 120000, "date": "2026-11-04", "pay_no": "20261104NP1902740310"}
    order = "주문번호 2026102690874681 주문일자 2026.10.26 결제상세 주문금액 3,120 원 네이버페이 포인트 사용 1,550 원 신용카드 1,570 원 배송정보 수령인 장*걸 주문상품 [메가MGC커피위크] (ICE)아메리카노 옵션 : 없음 주문금액 1,560 원 수량 1"
    assert parse_naverpay(order) == {"merchant": "[메가MGC커피위크] (ICE)아메리카노", "cost": 3120, "date": "2026-10-26", "pay_no": "2026102690874681"}
    full = "결제번호 N7 결제일자 2026.10.31 23:47 환불정보 가맹점명 주유소 취소요청일자 2026.10.31 23:49 취소상품 결제금액 150,000 원 환불금액 합계 150,000 원"
    part = "취소완료 결제번호 N3 취소일자 2026.11.11 결제처 레벨13 최종취소금액 28,400 원"
    assert parse_cancel(full) == {"pay_no": "N7", "amount": 150000, "key": "N7:150000:2026.10.31 23:49"}
    assert parse_cancel(part)["amount"] == 28400 and parse_naverpay(full) is None and parse_cancel(online) is None

    # 대기 등록 self-check (임시 DB)
    import tempfile
    from pathlib import Path
    import utils.database as db
    db.DB_PATH = Path(tempfile.mkdtemp()) / "t.db"
    with db.get_db_connection() as c:
        c.execute("CREATE TABLE assets (id INTEGER PRIMARY KEY, date DATE, cost REAL)")
        c.execute("""CREATE TABLE pending_transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, pay_no TEXT NOT NULL UNIQUE,
            merchant TEXT NOT NULL, cost REAL NOT NULL, date DATE NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("CREATE TABLE pending_cancels (key TEXT PRIMARY KEY)")
        c.execute("INSERT INTO assets (date, cost) VALUES ('2026-10-30', 9000)")
    new = {"merchant": "A", "cost": 4500, "date": "2026-10-31", "pay_no": "N8"}
    manual = {"merchant": "B", "cost": 9000, "date": "2026-10-30", "pay_no": "N2"}
    assert register_pending([new, manual]) == [new]            # E-1, E-3
    assert register_pending([new]) == []                       # E-2
    with db.get_db_connection() as c:                          # E-5: dismissed 후에도 재생성 안 됨
        c.execute("UPDATE pending_transactions SET status='dismissed'")
    assert register_pending([new]) == []
    with db.get_db_connection() as c:
        assert c.execute("SELECT COUNT(*) FROM pending_transactions").fetchone()[0] == 1
    # 취소: 전액 → dismissed, 부분 → 차감, 같은 취소 재처리 시 변화 없음
    p1 = {"merchant": "주유소", "cost": 150000, "date": "2026-10-31", "pay_no": "N7"}
    p3 = {"merchant": "레벨13", "cost": 120000, "date": "2026-11-04", "pay_no": "N3"}
    register_pending([p1, p3])
    cs = [parse_cancel(full), parse_cancel(part.replace("N3", "N3"))]
    assert apply_cancels(cs) == 2 and apply_cancels(cs) == 0
    with db.get_db_connection() as c:
        got = {r[0]: (r[1], r[2]) for r in c.execute("SELECT pay_no, status, cost FROM pending_transactions")}
    assert got["N7"] == ("dismissed", 0) and got["N3"] == ("pending", 91600), got
    print("ok")
