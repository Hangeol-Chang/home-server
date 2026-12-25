"""투자정보 정리/차트 모듈. asset-manager의 KIS 잔고 조회(kis_client)와는 별개."""
from fastapi import APIRouter

router = APIRouter(prefix="/invest", tags=["Invest"])


@router.get("/ping")
def ping():
    return {"ok": True}


@router.get("/holdings")
def holdings():
    """임시: 시장(계좌)별 최신 KIS 스냅샷의 잔고 + 보유 종목."""
    from utils.database import get_db_connection
    with get_db_connection() as conn:
        c = conn.cursor()
        out = []
        for m, d, total, cash, pnl, pchs in c.execute(
                "SELECT s.market,s.date,s.total_eval,s.cash,s.pnl,s.pchs FROM kis_summary s "
                "WHERE s.date=(SELECT MAX(date) FROM kis_summary WHERE market=s.market) ORDER BY s.market").fetchall():
            hs = c.execute("SELECT symbol,name,qty,eval_krw FROM kis_holdings WHERE date=? AND market=? "
                           "ORDER BY eval_krw DESC", (d, m)).fetchall()
            out.append({"market": m, "date": d, "total": total, "cash": cash, "pnl": pnl, "pchs": pchs,
                        "holdings": [{"symbol": h[0], "name": h[1], "qty": h[2], "eval": h[3]} for h in hs]})
    return {"accounts": out}
