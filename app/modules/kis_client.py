"""한국투자증권(KIS) 위탁계좌(01) 국내+해외 잔고 스냅샷 수집 + 주식 섹션 API.
키는 app/env/.env (KIS_APP_KEY, KIS_APP_SECRET, KIS_CANO). 키/토큰은 로그·응답에 쓰지 않는다."""
import json
import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from fastapi import APIRouter

from utils.database import get_db_connection

load_dotenv(Path(__file__).resolve().parent.parent / "env" / ".env")

BASE = "https://openapi.koreainvestment.com:9443"
TOKEN_FILE = Path(__file__).resolve().parent.parent / "data" / "kis_token.json"
ACNT_PRDT = "01"
TZ = {"KR": ZoneInfo("Asia/Seoul"), "US": ZoneInfo("America/New_York")}

router = APIRouter(prefix="/asset-manager/stocks", tags=["Stocks"])


# ── 토큰 (24h 캐시, 발급은 분당 1회 제한) ───────────────────────────────

def _token() -> str:
    try:
        c = json.loads(TOKEN_FILE.read_text())
        if c["expires_at"] > time.time() + 300:
            return c["token"]
    except Exception:
        pass
    r = requests.post(f"{BASE}/oauth2/tokenP", json={
        "grant_type": "client_credentials",
        "appkey": os.environ["KIS_APP_KEY"], "appsecret": os.environ["KIS_APP_SECRET"],
    }, timeout=15)
    j = r.json()
    if "access_token" not in j:  # 예: EGW00133(분당 1회 제한)
        raise RuntimeError(f"KIS token error: {j.get('error_code') or j.get('msg1') or r.status_code}")
    TOKEN_FILE.write_text(json.dumps({"token": j["access_token"],
                                      "expires_at": time.time() + int(j.get("expires_in", 86400))}))
    os.chmod(TOKEN_FILE, 0o600)
    return j["access_token"]


def _get(path: str, tr_id: str, params: dict, acnt: str = ACNT_PRDT, cont: bool = False):
    """(json, more). more = 응답 헤더 tr_cont가 M/F(다음 페이지 있음)."""
    h = {"authorization": f"Bearer {_token()}", "appkey": os.environ["KIS_APP_KEY"],
         "appsecret": os.environ["KIS_APP_SECRET"], "tr_id": tr_id, "custtype": "P"}
    if cont:
        h["tr_cont"] = "N"
    p = {"CANO": os.environ["KIS_CANO"], "ACNT_PRDT_CD": acnt, **params}
    r = requests.get(f"{BASE}{path}", headers=h, params=p, timeout=20)
    j = r.json()
    if j.get("rt_cd") != "0":
        raise RuntimeError(f"KIS {tr_id} error: {j.get('msg_cd')} {j.get('msg1')}")
    return j, r.headers.get("tr_cont", "") in ("M", "F")


MAX_PAGES = 20


def _paged(get_page):
    """get_page(fk, nk, cont) -> (json, more). 최대 MAX_PAGES. 도달하고도 더 있거나 오류면 예외(부분 저장 금지)."""
    fk = nk = ""
    outs, first = [], None
    for i in range(MAX_PAGES):
        j, more = get_page(fk, nk, i > 0)
        first = first or j
        outs += j.get("output1") or []
        if not more:
            return first, outs
        fk, nk = j.get("ctx_area_fk100", ""), j.get("ctx_area_nk100", "")
    raise RuntimeError(f"KIS pagination exceeded {MAX_PAGES} pages")


# ── 방어적 파싱 (종목별 필드는 실데이터 미검증) ─────────────────────────

def _num(row, keys):
    """후보 키 중 처음 숫자로 읽히는 값. 없으면 None."""
    for k in keys:
        try:
            v = row.get(k)
            if v not in (None, ""):
                return float(str(v).replace(",", ""))
        except (ValueError, AttributeError):
            continue
    return None


def _str(row, keys):
    for k in keys:
        if row.get(k):
            return str(row[k]).strip()
    return None


def parse_holdings(rows, eval_keys):
    out = []
    for r in rows or []:
        try:
            name = _str(r, ["prdt_name", "ovrs_item_name", "pdno_name"])
            sym = _str(r, ["pdno", "ovrs_pdno"]) or name
            ev = _num(r, eval_keys)
            if not name or ev is None:
                continue  # 이름/평가금액 없으면 그 종목만 스킵
            qty = _num(r, ["hldg_qty", "cblc_qty13", "ovrs_cblc_qty"]) or 0
            if qty == 0 and ev == 0:
                continue
            out.append({"symbol": sym, "name": name, "qty": qty, "eval": ev})
        except Exception:
            continue
    return out


def fetch_kr(acnt: str = ACNT_PRDT):
    j, rows = _paged(lambda fk, nk, cont: _get(
        "/uapi/domestic-stock/v1/trading/inquire-balance", "TTTC8434R", {
            "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02", "UNPR_DVSN": "01",
            "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00",
            "CTX_AREA_FK100": fk, "CTX_AREA_NK100": nk}, acnt, cont))
    s = (j.get("output2") or [{}])[0]  # 요약은 마지막이 아닌 첫 페이지 기준(전체 합계 동일)
    hold = parse_holdings(rows, ["evlu_amt"])
    total = _num(s, ["tot_evlu_amt"])
    if total is None:
        total = sum(h["eval"] for h in hold)
    return {"total": total, "cash": _num(s, ["dnca_tot_amt"]) or 0,
            "pnl": _num(s, ["evlu_pfls_smtl_amt"]) or 0,
            "pchs": _num(s, ["pchs_amt_smtl_amt"]) or 0}, hold


def fetch_us():
    # 체결기준현재잔고, 원화(01) 환산 요청. 필드명 미검증 → 후보 키
    j, _ = _get("/uapi/overseas-stock/v1/trading/inquire-present-balance", "CTRP6504R", {
        "WCRC_FRCR_DVSN_CD": "01", "NATN_CD": "000", "TR_MKET_CD": "00", "INQR_DVSN_CD": "00"})
    hold = parse_holdings(j.get("output1"), ["evlu_amt2", "frcr_evlu_amt2", "ovrs_stck_evlu_amt"])
    o3 = j.get("output3") or {}
    if isinstance(o3, list):
        o3 = o3[0] if o3 else {}
    total = _num(o3, ["evlu_amt_smtl_amt", "evlu_amt_smtl"])
    if total is None:
        total = sum(h["eval"] for h in hold)
    return {"total": total, "cash": 0,  # ponytail: 해외 예수금(외화) 미반영
            "pnl": _num(o3, ["evlu_pfls_amt_smtl", "tot_evlu_pfls_amt"]) or 0,
            "pchs": _num(o3, ["pchs_amt_smtl_amt", "pchs_amt_smtl"]) or 0}, hold


def fetch_cma():
    """CMA(21): 투자계좌자산현황. 필드명 미검증 → 후보 키. 평가금액 없으면 None."""
    j, _ = _get("/uapi/domestic-stock/v1/trading/inquire-account-balance", "CTRP6548R",
                {"INQR_DVSN_1": "", "BSPR_BF_DT_APLY_YN": ""}, "21")
    return parse_cma(j)


def parse_cma(j):
    o2 = j.get("output2") or {}
    if isinstance(o2, list):
        o2 = o2[0] if o2 else {}
    total = _num(o2, ["cma_evlu_amt", "tot_asst_amt"])
    if total is None:
        return None
    return {"total": total, "cash": 0, "pnl": 0, "pchs": 0}, [
        {"symbol": "CMA", "name": "CMA", "qty": 0, "eval": total}]


FETCH = {"KR": lambda: fetch_kr(), "US": lambda: fetch_us(), "PN": lambda: fetch_kr("22"), "CMA": fetch_cma}


def snapshot(market: str):
    """market: 'KR' | 'US' | 'PN'(연금 22) | 'CMA'(21). 같은 (날짜,시장)은 덮어쓴다. 실패는 로그만."""
    try:
        res = FETCH[market]()
        if res is None:
            print(f"[KIS] snapshot {market} skipped: no data")
            return
        s, hold = res
        day = datetime.now(TZ.get(market, TZ["KR"])).strftime("%Y-%m-%d")
        with get_db_connection() as conn:
            c = conn.cursor()
            c.execute("INSERT OR REPLACE INTO kis_summary(date,market,total_eval,cash,pnl,pchs) VALUES(?,?,?,?,?,?)",
                      (day, market, s["total"], s["cash"], s["pnl"], s["pchs"]))
            c.execute("DELETE FROM kis_holdings WHERE date=? AND market=?", (day, market))
            c.executemany("INSERT OR REPLACE INTO kis_holdings(date,market,symbol,name,qty,eval_krw) VALUES(?,?,?,?,?,?)",
                          [(day, market, h["symbol"], h["name"], h["qty"], h["eval"]) for h in hold])
        print(f"[KIS] snapshot {market} {day}: {len(hold)} holdings")
    except Exception as e:
        print(f"[KIS] snapshot {market} failed: {e}")


# ── 월별 집계 ───────────────────────────────────────────────────────

def build_overview(summ, holds, this_month):
    """summ: [(date,market,total,pnl,pchs)], holds: [(date,market,name,eval)].
    월별 = 시장별 그 달 마지막 스냅샷을 합산. 반환 dict."""
    last = {}  # (month, market) -> last date
    for d, m, *_ in summ:
        k = (d[:7], m)
        if k not in last or d > last[k]:
            last[k] = d
    months = {}
    for d, m, total, *_ in summ:
        if last[(d[:7], m)] == d:
            mo = months.setdefault(d[:7], {"month": d[:7], "balance": 0, "holdings": {}})
            mo["balance"] += total
    for d, m, name, ev in holds:
        if last.get((d[:7], m)) == d:
            h = months[d[:7]]["holdings"]
            h[name] = h.get(name, 0) + ev
    series = [{"month": k, "balance": v["balance"],
               "holdings": [{"name": n, "eval": e} for n, e in v["holdings"].items()]}
              for k, v in sorted(months.items())]
    # 최신 스냅샷 기준 전체 수익률 (KIS 평가손익/매입, 입출금 미반영)
    latest = {}
    for d, m, total, pnl, pchs in summ:
        if m not in latest or d > latest[m][0]:
            latest[m] = (d, total, pnl, pchs)
    pnl = sum(v[2] for v in latest.values())
    pchs = sum(v[3] for v in latest.values())
    total_rate = pnl / pchs * 100 if pchs else None
    # 이번 달 = (현재 − 전월말 잔고)/전월말. 입출금 미반영. ponytail: 전월 스냅샷 없으면 None
    cur = next((s for s in series if s["month"] == this_month), None)
    prev = [s for s in series if s["month"] < this_month]
    month_rate = None
    if cur and prev and prev[-1]["balance"]:
        month_rate = (cur["balance"] - prev[-1]["balance"]) / prev[-1]["balance"] * 100
    return {"balance": series[-1]["balance"] if series else None,
            "total_return": total_rate, "month_return": month_rate, "months": series}


@router.get("/overview")
def overview():
    with get_db_connection() as conn:
        c = conn.cursor()
        summ = [tuple(r) for r in c.execute("SELECT date,market,total_eval,pnl,pchs FROM kis_summary")]
        holds = [tuple(r) for r in c.execute("SELECT date,market,name,eval_krw FROM kis_holdings")]
    return build_overview(summ, holds, datetime.now(TZ["KR"]).strftime("%Y-%m"))


def _self_check():
    # 방어적 파서: 이름 없는 행/평가금액 없는 행 스킵, 콤마 숫자 처리
    rows = [{"pdno": "005930", "prdt_name": "삼성전자", "hldg_qty": "3", "evlu_amt": "210,000"},
            {"pdno": "X", "hldg_qty": "1", "evlu_amt": "5"}, {"prdt_name": "무금액"}, "bad"]
    assert parse_holdings(rows, ["evlu_amt"]) == [{"symbol": "005930", "name": "삼성전자", "qty": 3.0, "eval": 210000.0}]
    assert parse_holdings(None, ["evlu_amt"]) == []
    # 월 집계: 시장별 월 마지막 스냅샷 합산, 전월 대비 수익률
    summ = [("2026-11-28", "KR", 100, 0, 100), ("2026-11-30", "KR", 110, 10, 100),
            ("2026-11-30", "US", 50, 0, 50),
            ("2026-12-10", "KR", 132, 32, 100), ("2026-12-11", "KR", 144, 44, 100)]
    holds = [("2026-11-28", "KR", "A", 100), ("2026-11-30", "KR", "A", 110), ("2026-11-30", "US", "B", 50),
             ("2026-12-11", "KR", "A", 144)]
    o = build_overview(summ, holds, "2026-12")
    assert [m["balance"] for m in o["months"]] == [160, 144]
    assert {h["name"]: h["eval"] for h in o["months"][0]["holdings"]} == {"A": 110, "B": 50}
    assert round(o["month_return"], 2) == -10.0  # (144-160)/160
    assert build_overview([], [], "2026-12")["balance"] is None
    # CMA 파서
    assert parse_cma({"output2": {"tot_asst_amt": "1,000"}})[1] == [{"symbol": "CMA", "name": "CMA", "qty": 0, "eval": 1000.0}]
    assert parse_cma({"output2": [{}]}) is None
    # 연속조회: 3페이지 합침 / 20페이지 초과는 예외
    pages = iter([({"output1": [1], "ctx_area_fk100": "a"}, True), ({"output1": [2]}, True), ({"output1": [3]}, False)])
    assert _paged(lambda fk, nk, c: next(pages))[1] == [1, 2, 3]
    try:
        _paged(lambda fk, nk, c: ({"output1": [1]}, True))
        raise AssertionError("should raise")
    except RuntimeError:
        pass
    print("kis_client self-check ok")


if __name__ == "__main__":
    _self_check()
