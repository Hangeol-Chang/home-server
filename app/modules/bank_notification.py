"""폰(MacroDroid 등)이 보낸 은행 알림 원문을 받아 입금은 등록대기로, 입출금은 계좌 잔액에 누적."""
import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta, timezone

import requests
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from pydantic import BaseModel, Field

from utils.database import get_db_connection

router = APIRouter(tags=["bank-notification"])
KST = timezone(timedelta(hours=9))


def parse_deposit(text: str):
    """입금 알림 → {cost, merchant} (입금이 아니면 None)"""
    m = re.search(r"입금\s*:?\s*([\d,]*\d)(?=\s*원|\s|$)", text)
    if not m:
        return None
    # SOL 푸시: "입금 N원 <입금자> <계좌별칭>(끝4자리)" / SMS: "... 잔액 N <입금자>"
    who = (re.search(r"원\s+([^\r\n]+?)\s+[^\s()]+\(\d{4}\)", text)
           or re.search(r"잔액\s*:?\s*[\d,]+\s*원?\s+(\S+)", text))
    return {"cost": int(m.group(1).replace(",", "")), "merchant": who.group(1) if who else "신한 입금"}


def save_deposit(text: str, now: datetime):
    """등록대기에 저장. 같은 분에 온 같은 원문은 중복으로 무시. 새로 저장됐을 때만 결과 반환"""
    p = parse_deposit(text)
    if not p or p["cost"] <= 0:
        return None
    if p["merchant"] == os.getenv("BANK_SELF_NAME", "").strip():  # 내 계좌 간 이체
        return None
    key = "bank:" + hashlib.sha256(f"{now:%Y%m%d%H%M}|{text}".encode()).hexdigest()[:24]
    with get_db_connection() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO pending_transactions (pay_no, merchant, cost, date) VALUES (?, ?, ?, ?)",
            (key, p["merchant"], p["cost"], now.date().isoformat()),
        )
        return p if cur.rowcount else None


def save_balance(text: str, now: datetime):
    """입출금 알림 1건을 잔액에 반영. 잔액을 입력한 적 없는 계좌, 중복 알림은 None"""
    # SOL 푸시: "입금 N원 <상대> <계좌별칭>(끝4자리)\n MM.DD HH:MM"
    m = re.search(r"(입금|출금)\s*([\d,]*\d)원\s+([^\r\n]+?)\s+[^\s()]+\((\d{4})\)\s+(\d\d\.\d\d \d\d:\d\d)", text)
    if not m:
        return None
    kind, amount, who, account, stamp = m.groups()
    amount = int(amount.replace(",", ""))
    # ponytail: 같은 분에 같은 상대·같은 금액이 두 번이면 1건으로 셈. 화면에서 잔액을 다시 입력해 맞춘다
    key = f"{now.year}|{stamp}|{kind}|{amount}|{who}|{account}"
    with get_db_connection() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO bank_balance (account, key, kind, amount, balance) "
            "SELECT account, ?, ?, ?, balance + ? FROM bank_balance WHERE account = ? ORDER BY id DESC LIMIT 1",
            (key, kind, amount, amount if kind == "입금" else -amount, account),
        )
        if not cur.rowcount:
            return None
        return conn.execute("SELECT balance FROM bank_balance WHERE id = ?", (cur.lastrowid,)).fetchone()[0]


def set_balance(account: str, balance: int):
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO bank_balance (account, kind, amount, balance) VALUES (?, 'manual', 0, ?)",
            (account, balance),
        )


class BalanceInput(BaseModel):
    account: str = Field(pattern=r"^\d{4}$")
    balance: int


@router.get("/asset-manager/bank-balance")
def get_bank_balances():
    """계좌별 최신 잔액"""
    with get_db_connection() as conn:
        rows = conn.execute(
            "SELECT account, balance, created_at FROM bank_balance "
            "WHERE id IN (SELECT MAX(id) FROM bank_balance GROUP BY account) ORDER BY account"
        ).fetchall()
    return [dict(r) for r in rows]


@router.put("/asset-manager/bank-balance")
def put_bank_balance(body: BalanceInput):
    set_balance(body.account, body.balance)
    return {"ok": True}


def _notify(content: str):
    webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if webhook:
        requests.post(webhook, json={"username": "자산관리봇", "content": content}, timeout=10)


@router.post("/bank-notification")
async def bank_notification(request: Request, background: BackgroundTasks, x_token: str = Header("")):
    token = os.getenv("BANK_NOTI_TOKEN", "")
    if not token or not hmac.compare_digest(x_token.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="invalid token")
    text = (await request.body())[:2000].decode("utf-8", "replace").strip()
    print(f"[BankNoti] {text!r}")  # 파서 보정용 원문 로그
    now = datetime.now(KST)
    balance = save_balance(text, now)
    saved = save_deposit(text, now)
    if saved:
        background.add_task(_notify, f"💰 **입금** {saved['merchant']} — {saved['cost']:,}원 (등록대기)")
    elif "입금" in text and not parse_deposit(text):
        background.add_task(_notify, f"⚠️ 입금 알림 해석 실패:\n{text}")
    return {"saved": bool(saved), "balance_saved": balance is not None}


if __name__ == "__main__":
    import tempfile
    from pathlib import Path
    import utils.database as db

    sms = "[Web발신] 신한12/20 14:30 110-***-123456 입금 10,000 잔액 1,234,567 홍길동"
    assert parse_deposit(sms) == {"cost": 10000, "merchant": "홍길동"}
    push = "입금 1,000원 홍길동 입출금(1234)\r\n12.20 11:46"
    assert parse_deposit(push) == {"cost": 1000, "merchant": "홍길동"}
    assert parse_deposit("입금 5,000원") == {"cost": 5000, "merchant": "신한 입금"}
    assert parse_deposit("출금 5,000원 잔액 1,000원") is None
    assert parse_deposit("입금알림 12/20") is None
    db.DB_PATH = Path(tempfile.mkdtemp()) / "t.db"
    db.init_database()
    now = datetime.now(KST)
    os.environ["BANK_SELF_NAME"] = "나"
    assert save_deposit(sms, now) and save_deposit(sms, now) is None
    assert save_deposit("입금 1,000원 나 입출금(1234)", now) is None
    out = "출금\n10,000원 카카오페이 입출금(6313)\r\n12.31 14:54 \n10,000원 카카오페이 입출금(6313)\r\n12.31 14:54"
    assert save_balance(out, now) is None  # 잔액 입력 전
    set_balance("6313", 50000)
    assert save_balance(out, now) == 40000 and save_balance(out, now) is None
    assert save_balance("입금 1,000원 나 입출금(6313)\r\n12.31 14:55", now) == 41000  # 내 계좌 이체도 잔액에는 반영
    assert get_bank_balances()[0]["balance"] == 41000
    print("ok")
