"""투자정보 정리/차트 모듈. asset-manager의 KIS 잔고 조회(kis_client)와는 별개."""
import os

from fastapi import APIRouter

router = APIRouter(prefix="/invest", tags=["Invest"])


@router.get("/ping")
def ping():
    return {"ok": True}


@router.get("/holdings")
def holdings():
    """임시: 시장(계좌)별 최신 KIS 스냅샷의 잔고 + 보유 종목."""
    from utils.database import get_db_connection
    import modules.kis_client  # noqa: F401  (.env 로드)
    cano = os.getenv("KIS_CANO")
    numbers = {m: f"{cano}-{p}" for m, p in (("KR", "01"), ("US", "01"), ("PN", "22"), ("CMA", "21")) if cano}
    numbers |= {"ISA": os.getenv("KIS2_ISA_ACCOUNT"), "IRP": os.getenv("KIS2_IRP_ACCOUNT")}
    with get_db_connection() as conn:
        c = conn.cursor()
        out = []
        for m, d, total, cash, pnl, pchs in c.execute(
                "SELECT s.market,s.date,s.total_eval,s.cash,s.pnl,s.pchs FROM kis_summary s "
                "WHERE s.date=(SELECT MAX(date) FROM kis_summary WHERE market=s.market) ORDER BY s.market").fetchall():
            hs = c.execute("SELECT symbol,name,qty,eval_krw,avg_price,price,pnl_rate FROM kis_holdings WHERE date=? AND market=? "
                           "ORDER BY eval_krw DESC", (d, m)).fetchall()
            out.append({"market": m, "date": d, "total": total, "cash": cash, "pnl": pnl, "pchs": pchs,
                        "number": numbers.get(m),
                        "holdings": [dict(zip(("symbol", "name", "qty", "eval", "avg", "price", "rate"), h)) for h in hs]})
    return {"accounts": out}
