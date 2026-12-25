"""투자정보 정리/차트 모듈. asset-manager의 KIS 잔고 조회(kis_client)와는 별개."""
from fastapi import APIRouter

router = APIRouter(prefix="/invest", tags=["Invest"])


@router.get("/ping")
def ping():
    return {"ok": True}
