from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.api import accounts, auth, csv_quotes, daily_quotes, funds, local_quotes, portfolio, quant
from app.quant2.api import data_routes as quant2_data_routes
from app.quant2.api import screener_routes as quant2_screener_routes
from app.quant2.api import factor_routes as quant2_factor_routes
from app.quant2.api import news_routes as quant2_news_routes
from app.quant2.api import calendar_routes as quant2_calendar_routes
from app.quant2.api import foundation_routes as quant2_foundation_routes
from app.quant2.api import index_routes as quant2_index_routes
from app.quant2.api import etf_routes as quant2_etf_routes
from app.quant2.api import stock_routes as quant2_stock_routes
from app.quant2.api import corporate_action_routes as quant2_corp_action_routes
from app.quant2.api import cross_source_routes as quant2_cross_source_routes
from app.quant2.api import quality_governance_routes as quant2_quality_routes
from app.quant2.api import product_routes as quant2_product_routes
from app.quant2.api import coverage_routes as quant2_coverage_routes
from app.database import get_db


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response


app = FastAPI(title="Private Fund Manager API", version="0.1.0", docs_url="/docs", redoc_url=None)
app.add_middleware(SecurityHeadersMiddleware)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(accounts.router, prefix="/api/v1")
app.include_router(csv_quotes.router, prefix="/api/v1")
app.include_router(daily_quotes.router, prefix="/api/v1")
app.include_router(local_quotes.router, prefix="/api/v1")
app.include_router(portfolio.router, prefix="/api/v1")
app.include_router(funds.router, prefix="/api/v1")
app.include_router(quant.router, prefix="/api/v1")
app.include_router(quant2_data_routes.router, prefix="/api/v1")
app.include_router(quant2_screener_routes.router, prefix="/api/v1")
app.include_router(quant2_factor_routes.router, prefix="/api/v1")
app.include_router(quant2_news_routes.router, prefix="/api/v1")
app.include_router(quant2_calendar_routes.router, prefix="/api/v1")
app.include_router(quant2_foundation_routes.router, prefix="/api/v1")
app.include_router(quant2_index_routes.router, prefix="/api/v1")
app.include_router(quant2_etf_routes.router, prefix="/api/v1")
app.include_router(quant2_stock_routes.router, prefix="/api/v1")
app.include_router(quant2_corp_action_routes.router, prefix="/api/v1")
app.include_router(quant2_cross_source_routes.router, prefix="/api/v1")
app.include_router(quant2_quality_routes.router, prefix="/api/v1")
app.include_router(quant2_product_routes.router, prefix="/api/v1")
app.include_router(quant2_coverage_routes.router, prefix="/api/v1")


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok"}


@app.get("/ready", tags=["ops"])
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ready"}
