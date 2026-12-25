"""
API do GrowAds Painel (FastAPI + LangGraph).

Na pasta `apps/agents/src`:
    uvicorn main:app --port 4632 --no-proxy-headers
Documentação das rotas em http://127.0.0.1:4632/docs
"""

import logging
import time
from contextlib import asynccontextmanager

from core.config import APP_NAME, APP_VERSION, get_settings  # carrega o ambiente primeiro
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from auth import get_current_uid, validate_auth_config
from core.errors import NotConfigured
from core.logs import setup_logging
from db import close_db, engine, init_db
from rate_limit import RateLimitMiddleware, parse_rules
from routers.admin import router as admin_router
from routers.agents import router as agents_router
from routers.articles_crud import router as articles_crud_router
from routers.auth import router as auth_router
from routers.content_analysis import router as analysis_router
from routers.credits import router as credits_router
from routers.credits import webhook_router as credits_webhook_router
from routers.diagnostics import router as diagnostics_router
from routers.files import router as files_router
from routers.onboarding import router as onboarding_router
from routers.publish import router as publish_router
from routers.rag import router as rag_router
from routers.reference import router as reference_router
from routers.settings import router as settings_router
from routers.workspaces import router as workspaces_router
from schemas import HealthResponse
from services import llm
from services.analytics import posthog_client

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
setup_logging(get_settings().log_level)
logger = logging.getLogger("growads.api")

try:
    validate_auth_config()
    parse_rules(get_settings().rate_limit_default)
except (RuntimeError, ValueError) as exc:
    raise SystemExit(f"Configuração inválida: {exc}")

_start_time = 0.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _start_time
    _start_time = time.time()
    await init_db()
    logger.info("%s %s no ar", APP_NAME, APP_VERSION)
    yield
    await close_db()
    posthog_client.shutdown()


app = FastAPI(
    title=APP_NAME,
    description="Geração de artigos para WordPress com agentes. Progresso em tempo real por SSE.",
    version=APP_VERSION,
    lifespan=lifespan,
)

# ─── Erros ───────────────────────────────────────────────────────


@app.exception_handler(NotConfigured)
async def _not_configured(_request: Request, exc: NotConfigured):
    return JSONResponse(status_code=503, content={"detail": {"code": exc.code, "error": exc.message}})


@app.exception_handler(RequestValidationError)
async def _invalid_request(_request: Request, exc: RequestValidationError):
    # Sem `input` nem `ctx`: a resposta não devolve senha nem o corpo enviado.
    errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(Exception)
async def _unexpected(_request: Request, exc: Exception):
    logger.error("Erro não tratado: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": {"code": "INTERNAL_ERROR", "error": "Erro interno. Veja o log da API."}},
    )


# ─── Proteções ───────────────────────────────────────────────────

app.add_middleware(RateLimitMiddleware)


@app.middleware("http")
async def _check_host(request: Request, call_next):
    """Só responde aos nomes de `ALLOWED_HOSTS` (barra troca de DNS contra a API local)."""
    allowed = get_settings().allowed_host_list
    host = request.headers.get("host", "").lower()
    name = host[: host.find("]") + 1] if host.startswith("[") else host.split(":")[0]
    if "*" not in allowed and name not in allowed:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": "HOST_NOT_ALLOWED", "error": "Endereço fora de ALLOWED_HOSTS."}},
        )
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["Retry-After", "Content-Disposition"],
)

# ─── Rotas ───────────────────────────────────────────────────────

_auth = [Depends(get_current_uid)]

app.include_router(auth_router)
app.include_router(files_router)
for _router in (
    agents_router, settings_router, publish_router, onboarding_router, analysis_router,
    admin_router, workspaces_router, articles_crud_router, rag_router, reference_router,
    credits_router, diagnostics_router,
):
    app.include_router(_router, dependencies=_auth)
# O aviso de pagamento vem do MercadoPago: sem sessão, conferido por assinatura.
app.include_router(credits_webhook_router)


@app.get("/api/v1/health", response_model=HealthResponse, tags=["system"], summary="Saúde da API")
async def health_check():
    """`degraded` quando o banco não responde."""
    database = "healthy"
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1 FROM local_users LIMIT 1"))
    except Exception:
        database = "degraded"
    return HealthResponse(
        status=database,
        version=APP_VERSION,
        model=llm.resolve_model("writer"),
        llm_provider=llm.provider(),
        llm_configured=llm.is_configured(),
        uptime_seconds=round(time.time() - _start_time, 2) if _start_time else 0.0,
    )


@app.get("/", tags=["system"], include_in_schema=False)
async def root():
    return {"app": APP_NAME, "version": APP_VERSION, "docs": "/docs", "health": "/api/v1/health"}
