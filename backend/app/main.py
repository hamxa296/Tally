"""Tally API entry point. Run locally with: uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import db_guard, logging_filter  # noqa: F401  (storage guard + log scrubbing)
from app.config import get_settings
from app.db import Base, engine
from app.money import MoneyError
from app.sensitive import SensitiveDataBlocked
from app.routers import assistant, auth, budget, gmail_push, inbox, loans, insights, money, moves, notifications, rules, transactions
from app.services.ledger import InvalidOperation, InvariantViolation, LedgerError, NotFound, ProtectedPotError


MAX_BODY = 1_000_000  # 1 MB: alert emails are ~50 KB; anything bigger is refused before parsing

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # financial data must not sit in browser/proxy caches
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if not s.database_url.startswith("sqlite") and s.secret_key.startswith("dev-only"):
        raise RuntimeError("Set TALLY_SECRET_KEY before running against a real database")
    logging_filter.install()
    if s.database_url.startswith("sqlite"):
        Base.metadata.create_all(engine)  # local dev only; Postgres schema comes from Alembic (alembic upgrade head)
    yield


app = FastAPI(title="Tally API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[get_settings().frontend_origin],  # only the Tally web client (3.4)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _harden(request: Request, call_next):
    length = request.headers.get("content-length")
    if length is not None and (not length.isdigit() or int(length) > MAX_BODY):
        return JSONResponse(status_code=413, content={"error": "payload_too_large"}, headers=SECURITY_HEADERS)
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


@app.exception_handler(LedgerError)
def _ledger_error(_: Request, exc: LedgerError):
    code = {NotFound: 404, ProtectedPotError: 409, InvalidOperation: 400, InvariantViolation: 500}.get(type(exc), 400)
    body = {"error": exc.code, "detail": str(exc)}
    if isinstance(exc, ProtectedPotError):
        body.update(pot_id=exc.pot_id, amount_paisa=exc.amount, balance_after_paisa=exc.balance_after)
    return JSONResponse(status_code=code, content=body)


@app.exception_handler(SensitiveDataBlocked)
def _blocked(_: Request, exc: SensitiveDataBlocked):
    # Deliberately vague: never echo the offending value back.
    return JSONResponse(status_code=422, content={"error": "sensitive_content_blocked",
                                                  "detail": "This looks like it contains a code or password, "
                                                            "so it was not saved."})


@app.exception_handler(MoneyError)
def _money_error(_: Request, exc: MoneyError):
    return JSONResponse(status_code=422, content={"error": "invalid_amount", "detail": str(exc)})


@app.api_route("/health", methods=["GET", "HEAD"], tags=["meta"])  # HEAD: uptime checks and CI wait-on
def health():
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(money.router)
app.include_router(transactions.router)
app.include_router(inbox.router)
app.include_router(loans.router)
app.include_router(loans.people)
app.include_router(moves.router)
app.include_router(loans.pair)
app.include_router(gmail_push.router)
app.include_router(rules.router)
app.include_router(budget.router)
app.include_router(assistant.router)
app.include_router(notifications.router)
app.include_router(insights.router)
