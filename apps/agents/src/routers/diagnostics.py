"""
Diagnóstico do site conectado.

    GET  /api/v1/diagnostics          sites que podem ser conferidos e a última rodada de cada um
    POST /api/v1/diagnostics/run      roda (exige a confirmação de que o site é seu ou autorizado)
    GET  /api/v1/diagnostics/export   a última rodada em Markdown

Limites: só o site que passou no teste de conexão, uma rodada por site a cada 5 minutos.
"""

import logging
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from auth import get_current_uid
from core.errors import api_error
from db import get_session
from diagnostics.fetch import bare_host
from diagnostics.report import to_markdown
from diagnostics.runner import run_diagnostic
from models import DiagnosticRun, WPCredentials
from services.url_validation import BlockedAddress, check_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/diagnostics", tags=["diagnostics"])

COOLDOWN_SECONDS = 300
# Reserva em memória, feita antes de qualquer espera: dois pedidos juntos não rodam os dois.
_reserved: dict[str, float] = {}


class RunRequest(BaseModel):
    site_url: str = Field(..., max_length=500)
    authorized: bool = Field(default=False, description="Este site é meu ou tenho autorização")


def _wait(started: float | None, now: float) -> int:
    if started is None or now - started >= COOLDOWN_SECONDS:
        return 0
    return max(1, int(COOLDOWN_SECONDS - (now - started)))


def _too_soon(wait: int):
    return api_error(
        429, "DIAGNOSTIC_TOO_SOON",
        f"Uma rodada por site a cada 5 minutos. Tente de novo em {(wait + 59) // 60} min.",
        headers={"Retry-After": str(wait)},
    )


async def _connected_sites(session, uid: str) -> list[str]:
    rows = await session.execute(
        select(WPCredentials.wp_url).where(WPCredentials.tenant_id == uid, WPCredentials.is_connected.is_(True))
    )
    return [url.strip().rstrip("/") for url in rows.scalars() if url]


async def _last_start(session, host: str) -> int | None:
    return (
        await session.execute(select(func.max(DiagnosticRun.started_at)).where(DiagnosticRun.host == host))
    ).scalar()


async def _row(session, uid: str, url: str) -> DiagnosticRun | None:
    return (
        await session.execute(
            select(DiagnosticRun).where(DiagnosticRun.owner_id == uid, DiagnosticRun.site_url == url)
        )
    ).scalar_one_or_none()


@router.get("", summary="Sites conectados e a última rodada de cada um")
async def list_diagnostics(uid: str = Depends(get_current_uid)):
    now = time.time()
    sites = []
    async with get_session() as session:
        for url in await _connected_sites(session, uid):
            host = bare_host(urlsplit(url).hostname or "")
            row = await _row(session, uid, url)
            last = max(filter(None, (await _last_start(session, host), _reserved.get(host))), default=None)
            sites.append({"url": url, "last_run": row.result if row else None, "retry_after": _wait(last, now)})
    return {"sites": sites, "cooldown_seconds": COOLDOWN_SECONDS}


@router.post("/run", summary="Roda o diagnóstico em um site conectado")
async def run(request: RunRequest, uid: str = Depends(get_current_uid)):
    if not request.authorized:
        raise api_error(
            400, "AUTHORIZATION_REQUIRED", "Marque que o site é seu ou que você tem autorização para conferir."
        )
    url = request.site_url.strip().rstrip("/")
    async with get_session() as session:
        if url not in await _connected_sites(session, uid):
            raise api_error(
                404, "SITE_NOT_CONNECTED", "Só dá para conferir um site conectado e testado. Conecte em Sites."
            )
    try:
        await check_url(url)
    except BlockedAddress as exc:
        raise api_error(400, "WP_URL_BLOCKED", str(exc))

    host = bare_host(urlsplit(url).hostname or "")
    now = time.time()
    if wait := _wait(_reserved.get(host), now):
        raise _too_soon(wait)
    _reserved[host] = now

    async with get_session() as session:
        last = await _last_start(session, host)
        if wait := _wait(last, now):
            _reserved[host] = last
            raise _too_soon(wait)
        row = await _row(session, uid, url)
        if row:
            row.started_at = int(now)
        else:
            session.add(DiagnosticRun(owner_id=uid, site_url=url, host=host, started_at=int(now)))

    result = await run_diagnostic(url)

    async with get_session() as session:
        row = await _row(session, uid, url)
        if row:
            row.result = result
    logger.info("Diagnóstico rodado: %d requisições", result["requisicoes"])
    return result


@router.get("/export", summary="Última rodada em Markdown", response_class=PlainTextResponse)
async def export(site_url: str, uid: str = Depends(get_current_uid)):
    async with get_session() as session:
        row = await _row(session, uid, site_url.strip().rstrip("/"))
    if not row or not row.result:
        raise api_error(404, "DIAGNOSTIC_NOT_FOUND", "Ainda não há rodada para este site.")
    name = "".join(c if c.isascii() and (c.isalnum() or c in ".-") else "-" for c in row.host) or "site"
    return PlainTextResponse(
        to_markdown(row.result),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="diagnostico-{name}.md"'},
    )
