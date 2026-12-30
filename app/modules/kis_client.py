"""한국투자증권(KIS) 위탁계좌(01) 국내+해외 잔고 스냅샷 수집 + 주식 섹션 API.
키는 app/env/.env (KIS_APP_KEY, KIS_APP_SECRET, KIS_CANO / KIS2_* = ISA·IRP). 키/토큰은 로그·응답에 쓰지 않는다."""
import json
import os
import tempfile
import threading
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
DATA = Path(__file__).resolve().parent.parent / "data"
ACNT_PRDT = "01"
TZ = {"KR": ZoneInfo("Asia/Seoul"), "US": ZoneInfo("America/New_York")}

router = APIRouter(prefix="/asset-manager/stocks", tags=["Stocks"])


# ── 토큰 (24h 캐시, 발급은 분당 1회 제한) ───────────────────────────────

_token_lock = threading.Lock()  # 동시 실행 작업(ISA·IRP 등)의 중복 발급 방지


def _token(app: str = "KIS", force: bool = False) -> str:
    """app: 'KIS'(위탁/CMA/연금) | 'KIS2'(ISA/IRP, 별도 앱키). 토큰 파일 앱별 분리.
    force=True면 캐시를 무시하고 새로 발급."""
    with _token_lock:
        return _cached_or_new_token(app, force)


def refresh_tokens():
    """평일 정해진 시각에 두 앱 토큰을 함께 발급. 실패하면 다음 _get이 필요할 때 발급."""
    for app in ("KIS", "KIS2"):
        try:
            _token(app, force=True)
        except Exception as e:
            print(f"[KIS] token refresh {app} failed: {e}")


def _cached_or_new_token(app: str, force: bool) -> str:
    tf = DATA / ("kis_token.json" if app == "KIS" else f"{app.lower()}_token.json")
    try:
        c = json.loads(tf.read_text())
        if not force and c["expires_at"] > time.time() + 300:
            return c["token"]
    except Exception:
        pass
    r = requests.post(f"{BASE}/oauth2/tokenP", json={
        "grant_type": "client_credentials",
        "appkey": os.environ[f"{app}_APP_KEY"], "appsecret": os.environ[f"{app}_APP_SECRET"],
    }, timeout=15)
    j = r.json()
    if "access_token" not in j:  # 예: EGW00133(분당 1회 제한)
        raise RuntimeError(f"KIS token error: {j.get('error_code') or j.get('msg1') or r.status_code}")
    tf.write_text(json.dumps({"token": j["access_token"],
                              "expires_at": time.time() + int(j.get("expires_in", 86400))}))
    os.chmod(tf, 0o600)
    print(f"[KIS] token issued: {app}")
    return j["access_token"]


def _get(path: str, tr_id: str, params: dict, acnt: str = ACNT_PRDT, cont: bool = False,
         app: str = "KIS", cano: str | None = None):
    """(json, more). more = 응답 헤더 tr_cont가 M/F(다음 페이지 있음)."""
    h = {"authorization": f"Bearer {_token(app)}", "appkey": os.environ[f"{app}_APP_KEY"],
         "appsecret": os.environ[f"{app}_APP_SECRET"], "tr_id": tr_id, "custtype": "P"}
    if cont:
        h["tr_cont"] = "N"
    p = {"CANO": cano or os.environ["KIS_CANO"], "ACNT_PRDT_CD": acnt, **params}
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
            out.append({"symbol": sym, "name": name, "qty": qty, "eval": ev,
                        "avg": _num(r, ["pchs_avg_pric", "avg_unpr3"]),
                        "price": _num(r, ["prpr", "ovrs_now_pric1", "now_pric2"]),
                        "rate": _num(r, ["evlu_pfls_rt", "evlu_pfls_rt1"])})
        except Exception:
            continue
    return out


def fetch_kr(acnt: str = ACNT_PRDT, app: str = "KIS", cano: str | None = None):
    j, rows = _paged(lambda fk, nk, cont: _get(
        "/uapi/domestic-stock/v1/trading/inquire-balance", "TTTC8434R", {
            "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02", "UNPR_DVSN": "01",
            "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00",
            "CTX_AREA_FK100": fk, "CTX_AREA_NK100": nk}, acnt, cont, app, cano))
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


def _kis2(env: str):
    """KIS2_*_ACCOUNT='8자리-2자리' → (cano, 상품코드)"""
    cano, prdt = os.environ[env].strip().split("-")
    return cano, prdt


def fetch_isa():
    cano, prdt = _kis2("KIS2_ISA_ACCOUNT")
    return fetch_kr(prdt, "KIS2", cano)


def fetch_irp():
    """IRP: 퇴직연금 잔고조회. 필드명 미검증 → 후보 키 (output2 요약, output1 종목)."""
    cano, prdt = _kis2("KIS2_IRP_ACCOUNT")
    j, _ = _get("/uapi/domestic-stock/v1/trading/pension/inquire-balance", "TTTC2208R",
                {"ACCA_DVSN_CD": "00", "INQR_DVSN": "00", "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""},
                prdt, False, "KIS2", cano)
    hold = parse_holdings(j.get("output1"), ["evlu_amt"])
    o2 = j.get("output2") or {}
    if isinstance(o2, list):
        o2 = o2[0] if o2 else {}
    total = _num(o2, ["tot_evlu_amt", "evlu_amt_smtl_amt", "scts_evlu_amt"])
    if total is None:
        total = sum(h["eval"] for h in hold)
    return {"total": total, "cash": _num(o2, ["dnca_tot_amt"]) or 0,
            "pnl": _num(o2, ["evlu_pfls_smtl_amt"]) or 0,
            "pchs": _num(o2, ["pchs_amt_smtl_amt"]) or 0}, hold


FETCH = {"KR": lambda: fetch_kr(), "US": lambda: fetch_us(), "PN": lambda: fetch_kr("22"), "CMA": fetch_cma,
         "ISA": fetch_isa, "IRP": fetch_irp}


def snapshot(market: str):
    """market: 'KR' | 'US' | 'PN'(연금 22) | 'CMA'(21) | 'ISA' | 'IRP'(KIS2 앱). 같은 (날짜,시장)은 덮어쓴다. 실패는 로그만."""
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
            c.executemany("INSERT OR REPLACE INTO kis_holdings(date,market,symbol,name,qty,eval_krw,avg_price,price,pnl_rate) "
                          "VALUES(?,?,?,?,?,?,?,?,?)",
                          [(day, market, h["symbol"], h["name"], h["qty"], h["eval"],
                            h.get("avg"), h.get("price"), h.get("rate")) for h in hold])
        print(f"[KIS] snapshot {market} {day}: {len(hold)} holdings")
    except Exception as e:
        print(f"[KIS] snapshot {market} failed: {e}")


# ── 월별 집계 / TWR ─────────────────────────────────────────────────

def _compound(rates):
    p = 1.0
    for r in rates:
        p *= 1 + r
    return p


def _twr_daily(summ, holds):
    """입출금을 몰라도 되는 일 수익률: Σ 전일수량×(오늘단가−전일단가) / 전일 총잔고.
    단가=평가금액/수량, 시장별 최신 스냅샷을 이월(carry-forward). 입금·추가매수는 전일 수량에 없어 수익에 안 섞인다.
    ponytail: 스냅샷 누락일은 직전 스냅샷과 비교(그 사이 매매는 오차), CMA/예수금은 수익 0."""
    tot = {(d, m): t for d, m, t, *_ in summ}
    pos = {}  # (d,m) -> {symbol: (qty, eval)}
    for d, m, sym, _n, q, ev in holds:
        pos.setdefault((d, m), {})[sym] = (q, ev)
    state_tot, state_pos, prev, out = {}, {}, None, {}
    for d in sorted({d for d, _ in tot}):
        for m in {m for dd, m in tot if dd == d}:
            state_tot[m], state_pos[m] = tot[(d, m)], pos.get((d, m), {})
        cur = ({(m, s): v for m, ps in state_pos.items() for s, v in ps.items()}, sum(state_tot.values()))
        if prev and prev[1] > 0:
            pnl = 0.0
            for k, (q0, e0) in prev[0].items():
                q1, e1 = cur[0].get(k, (0, 0))
                if q0 > 0 and q1 > 0:
                    pnl += q0 * (e1 / q1 - e0 / q0)
            out[d] = pnl / prev[1]
        prev = cur
    return out



def build_overview(summ, holds, this_month):
    """summ: [(date,market,total,pnl,pchs)], holds: [(date,market,symbol,name,qty,eval)].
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
    for d, m, _sym, name, _q, ev in holds:
        if last.get((d[:7], m)) == d:
            h = months[d[:7]]["holdings"]
            h[name] = h.get(name, 0) + ev
    series = [{"month": k, "balance": v["balance"],
               "holdings": [{"name": n, "eval": e} for n, e in v["holdings"].items()]}
              for k, v in sorted(months.items())]
    daily = _twr_daily(summ, holds)  # {날짜: 일 수익률}
    for s in series:
        rs = [r for d, r in daily.items() if d[:7] == s["month"]]
        s["return"] = (_compound(rs) - 1) * 100 if rs else None
    total_rate = (_compound(daily.values()) - 1) * 100 if daily else None
    mine = [r for d, r in daily.items() if d[:7] == this_month]
    month_rate = (_compound(mine) - 1) * 100 if mine else None
    return {"balance": series[-1]["balance"] if series else None,
            "total_return": total_rate, "month_return": month_rate, "months": series}


@router.get("/overview")
def overview():
    with get_db_connection() as conn:
        c = conn.cursor()
        summ = [tuple(r) for r in c.execute("SELECT date,market,total_eval,pnl,pchs FROM kis_summary")]
        holds = [tuple(r) for r in c.execute("SELECT date,market,symbol,name,qty,eval_krw FROM kis_holdings")]
    return build_overview(summ, holds, datetime.now(TZ["KR"]).strftime("%Y-%m"))


def _check_token():
    # 동시 요청 → 발급 1회, 유효 토큰 재사용, refresh_tokens는 앱별 1회 (발급 API는 가짜)
    global DATA
    calls, real_post, real_data, env = [], requests.post, DATA, dict(os.environ)

    class R:
        def json(self):
            return {"access_token": "t", "expires_in": 86400}

    def post(*a, **kw):
        calls.append(1)
        time.sleep(0.2)
        return R()

    try:
        with tempfile.TemporaryDirectory() as d:
            DATA, requests.post = Path(d), post
            os.environ.update({f"{a}_APP_{k}": "x" for a in ("KIS", "KIS2") for k in ("KEY", "SECRET")})
            ts = [threading.Thread(target=_token, args=("KIS2",)) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            _token("KIS2")
            assert len(calls) == 1, calls
            refresh_tokens()
            assert len(calls) == 3, calls
    finally:
        DATA, requests.post = real_data, real_post
        os.environ.clear()
        os.environ.update(env)


def _self_check():
    _check_token()
    # 방어적 파서: 이름 없는 행/평가금액 없는 행 스킵, 콤마 숫자 처리
    rows = [{"pdno": "005930", "prdt_name": "삼성전자", "hldg_qty": "3", "evlu_amt": "210,000"},
            {"pdno": "X", "hldg_qty": "1", "evlu_amt": "5"}, {"prdt_name": "무금액"}, "bad"]
    assert parse_holdings(rows, ["evlu_amt"]) == [{"symbol": "005930", "name": "삼성전자", "qty": 3.0, "eval": 210000.0,
                                                 "avg": None, "price": None, "rate": None}]
    assert parse_holdings(None, ["evlu_amt"]) == []
    # 월 집계: 시장별 월 마지막 스냅샷 합산, 전월 대비 수익률
    summ = [("2026-11-28", "KR", 100, 0, 100), ("2026-11-30", "KR", 110, 10, 100),
            ("2026-11-30", "US", 50, 0, 50),
            ("2026-12-10", "KR", 132, 32, 100), ("2026-12-11", "KR", 144, 44, 100)]
    holds = [("2026-11-28", "KR", "a", "A", 1, 100), ("2026-11-30", "KR", "a", "A", 1, 110),
             ("2026-11-30", "US", "b", "B", 1, 50), ("2026-12-11", "KR", "a", "A", 1, 144)]
    o = build_overview(summ, holds, "2026-12")
    assert [m["balance"] for m in o["months"]] == [160, 144]
    assert {h["name"]: h["eval"] for h in o["months"][0]["holdings"]} == {"A": 110, "B": 50}
    assert build_overview([], [], "2026-12")["balance"] is None
    # TWR: 100주×1000원, 2일차 +10% , 3일차 입금(현금 +1000만, 수량 불변) → 수익률 0, 4일차 추가매수 후 -10%
    S = [("2026-12-01", "KR", 100000, 0, 0), ("2026-12-02", "KR", 110000, 0, 0),
         ("2026-12-03", "KR", 1110000, 0, 0), ("2026-12-04", "KR", 1110000 - 10000 - 1000, 0, 0)]
    H = [("2026-12-01", "KR", "x", "X", 100, 100000), ("2026-12-02", "KR", "x", "X", 100, 110000),
         ("2026-12-03", "KR", "x", "X", 100, 110000),
         ("2026-12-04", "KR", "x", "X", 110, 110 * 900)]  # 추가매수 10주, 단가 1100→900
    d = _twr_daily(S, H)
    assert abs(d["2026-12-02"] - 0.10) < 1e-9 and abs(d["2026-12-03"]) < 1e-9  # 입금은 수익 아님
    assert abs(d["2026-12-04"] - 100 * (900 - 1100) / 1110000) < 1e-9
    r = build_overview(S, H, "2026-12")
    assert abs(r["month_return"] - r["total_return"]) < 1e-9 and r["month_return"] > 0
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
