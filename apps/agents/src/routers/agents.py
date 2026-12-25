"""
Geração de artigos pelo pipeline de agentes (LangGraph).

    POST /api/v1/articles/generate         progresso por SSE
    POST /api/v1/articles/generate/sync    espera o fim e devolve o artigo
    POST /api/v1/articles/generate/async   em segundo plano (consulta em /articles/tasks/{id})
    POST /api/v1/articles/generate/bulk    até 20 de uma vez, em segundo plano

Eventos SSE: `phase_update` (etapa concluída), `complete` (resultado) e `error`.
Entre um evento e outro vai um comentário `: ping` a cada `PING_SECONDS`, para a
conexão não ser cortada em etapa longa. A geração roda à parte da conexão: se o
navegador cair, ela termina e o artigo é gravado. O mesmo vale para o segundo
plano e o lote.

Com `article_id`, a geração atualiza esse artigo (se for de quem pede). Sem ele,
reaproveita o rascunho vazio de mesmo título ou cria um artigo novo.

As quatro rotas dividem as `MAX_CONCURRENT_GENERATIONS` vagas.
"""

import asyncio
import logging
import re
import time
import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select

from auth import get_current_uid
from core.config import ALLOWED_MODELS, get_settings
from core.errors import api_error
from db import get_session
from models import Article, WPCredentials
from schemas import ArticleRequest, ArticleResponse, ErrorResponse, SSEEvent, WPConnectionRequest
from services import llm
from services.analytics import posthog_client
from services.credit_service import (
    billing_on, check_and_deduct_credits, get_or_create_user, refund_credits,
)
from services.html_sanitizer import count_words
from services.sitemap import SitemapService
from services.telemetry import log_operation
from services.url_validation import BlockedAddress, check_url
from services.wordpress import WordPressClient, WordPressError
from state import outline_title
from taskstore import task_store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["articles"])

BULK_MAX = 20
PING_SECONDS = 10.0
_GENERIC_ERROR = "Não foi possível gerar o artigo. Tente de novo."
# Referências das tarefas em segundo plano, para o coletor não as descartar.
_background: set[asyncio.Task] = set()
_semaphore: asyncio.Semaphore | None = None


class GenerationError(Exception):
    """O pipeline terminou sem artigo."""


def _slots() -> asyncio.Semaphore:
    """Vagas de geração, comuns às quatro rotas."""
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(max(1, get_settings().max_concurrent_generations))
    return _semaphore


def _extract_h1(html: str) -> str:
    match = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.IGNORECASE | re.DOTALL)
    return re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else ""


def _plain(value):
    return value.model_dump() if hasattr(value, "model_dump") else value


def _title_for(state: dict, topic: str) -> str:
    return (_extract_h1(state.get("draft") or "") or outline_title(state) or topic)[:200]


async def _saved_wp_url(uid: str) -> str:
    """Site conectado em Configurações, usado para os links internos."""
    async with get_session() as db:
        creds = (
            await db.execute(select(WPCredentials).where(WPCredentials.tenant_id == uid))
        ).scalar_one_or_none()
    return (creds.wp_url or "") if creds else ""


async def _initial_state(request: ArticleRequest, uid: str, session_id: str) -> dict:
    return {
        "tenant_id": uid,
        "session_id": session_id,
        "goal": request.keyword.strip() or request.topic,
        "niche": request.niche or "tecnologia",
        "secondary_keywords": request.secondary_keywords or [],
        "brand_profile": request.brand_profile.model_dump() if request.brand_profile else None,
        "selected_model": request.model,
        "max_words": request.max_words,
        "wp_url": await _saved_wp_url(uid),
        "current_phase": "planning",
        "messages": [],
    }


async def _run_pipeline(state: dict):
    """Gera `(nó, atualização, estado acumulado)`. Levanta `GenerationError` sem rascunho."""
    from graph import compile_graph

    graph = compile_graph()
    config = {"configurable": {"thread_id": state["session_id"]}}
    final: dict = {}
    started = time.time()

    async def audit(status: str) -> None:
        await log_operation(
            state["tenant_id"], "article_generate", "pipeline", status=status,
            duration_ms=int((time.time() - started) * 1000), metadata={"topic": state["goal"][:200]},
        )

    try:
        async for event in graph.astream(state, config=config):
            for node, update in event.items():
                if node.startswith("__") or not isinstance(update, dict):
                    continue
                final.update(update)
                yield node, update, final
        if not final.get("draft"):
            raise GenerationError(str(final.get("error") or "sem rascunho"))
    except Exception:
        await audit("error")
        raise
    await audit("success")


def _progress(node: str, update: dict) -> dict:
    """Dados que a tela mostra quando uma etapa termina."""
    data: dict = {"node": node}
    if node == "researcher" and update.get("research_data"):
        sources = (_plain(update["research_data"]) or {}).get("sources", [])
        data.update(sources_found=len(sources), message=f"Pesquisa concluída: {len(sources)} fontes encontradas")
    elif node == "writer" and update.get("draft"):
        words = count_words(update["draft"])
        data.update(word_count=words, message=f"Artigo gerado: {words} palavras")
    elif node == "critic" and update.get("seo_review"):
        review = _plain(update["seo_review"])
        data.update(
            seo_review=review,
            score=review.get("score", 0),
            approved=review.get("approved", False),
            message=f"Avaliação: {review.get('score', 0)}/10",
        )
    else:
        data["message"] = f"Etapa concluída: {node}"
    return data


def _planning(state: dict) -> dict:
    """Fontes e pauta: o que as abas do editor mostram depois da geração."""
    return {
        "research_data": _plain(state.get("research_data")) or None,
        "keyword_brief": _plain(state.get("keyword_brief")) or None,
        "article_outline": _plain(state.get("article_outline")) or None,
    }


def _result(state: dict, topic: str) -> dict:
    draft = state.get("draft") or ""
    review = _plain(state.get("seo_review")) or {}
    result = {
        "word_count": count_words(draft),
        "draft": draft,
        "draft_preview": draft[:500],
        "title": _title_for(state, topic),
    }
    if review:
        result.update(seo_review=review, score=review.get("score", 0), approved=review.get("approved", False))
    return result


async def _placeholder(db, uid: str, topic: str) -> Article | None:
    """O rascunho vazio que o painel cria antes de pedir a geração."""
    return (
        await db.execute(
            select(Article)
            .where(Article.user_id == uid, Article.title == topic)
            .where(or_(Article.html_content.is_(None), Article.html_content == ""))
            .order_by(Article.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _target(db, uid: str, request: ArticleRequest) -> Article | None:
    """O artigo que esta geração atualiza: o de `article_id`, se for da pessoa, ou o rascunho vazio."""
    if request.article_id:
        article = await db.get(Article, request.article_id)
        if article and article.user_id == uid:
            return article
    return await _placeholder(db, uid, request.topic)


async def _mark_queued(uid: str, request: ArticleRequest, task_id: str) -> None:
    """Grava no artigo qual tarefa o está gerando, para quem recarregar o painel acompanhar."""
    if not request.article_id:
        return
    async with get_session() as db:
        article = await db.get(Article, request.article_id)
        if article and article.user_id == uid:
            article.generation_status = "generating"
            article.current_phase = "started"
            article.error_message = None
            article.async_task_id = task_id


async def _mark_failed(uid: str, request: ArticleRequest) -> None:
    """Sem isto, quem fechou o painel encontraria o artigo em "Gerando" para sempre."""
    try:
        async with get_session() as db:
            article = await _target(db, uid, request)
            if article:
                article.generation_status = "failed"
                article.error_message = _GENERIC_ERROR
                article.async_task_id = None
    except Exception as exc:
        logger.error("Estado do artigo não atualizado: %s", type(exc).__name__)


async def _save_article(uid: str, request: ArticleRequest, state: dict) -> str:
    """Grava o artigo gerado em `_target`; sem nenhum, cria um."""
    async with get_session() as db:
        article = await _target(db, uid, request)
        if article is None:
            article = Article(user_id=uid, keyword=request.keyword or "")
            db.add(article)
        article.title = _title_for(state, request.topic)
        article.html_content = state["draft"]
        article.generation_status = "generated"
        article.current_phase = "done"
        article.error_message = None
        article.async_task_id = None
        article.seo_review = _plain(state.get("seo_review"))
        for field, value in _planning(state).items():
            setattr(article, field, value)
        await db.flush()
        return article.id


async def _attach_image(article_id: str, title: str, niche: str) -> str:
    """Imagem de destaque. Sem ela o artigo continua válido."""
    from services.image_gen import generate_featured_image
    from services.storage import upload_image

    try:
        async with get_session() as db:
            article = await db.get(Article, article_id)
            if article and article.image_url:
                return article.image_url  # artigo gerado de novo mantém a capa
        image_bytes = await generate_featured_image(title=title, niche=niche)
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
        image_url = await upload_image(image_bytes, f"{slug}-featured.png")
        async with get_session() as db:
            article = await db.get(Article, article_id)
            if article:
                article.image_url = image_url
        return image_url
    except Exception as exc:
        logger.warning("Imagem não gerada: %s", type(exc).__name__)
        return ""


async def _refund(uid: str, reason: str) -> None:
    try:
        await refund_credits(uid, "article_generate", reason)
    except Exception as exc:
        logger.error("Reembolso não feito: %s", type(exc).__name__)


async def _charge(uid: str, description: str) -> None:
    llm.ensure_configured()  # antes de debitar: sem modelo não há o que cobrar
    await check_and_deduct_credits(uid, "article_generate", description)


def _start_stream_job(request: ArticleRequest, uid: str, task_id: str = "") -> asyncio.Queue:
    """Começa a geração em uma tarefa própria e devolve a fila de eventos dela."""
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def run() -> None:
        try:
            async for chunk in _generation_events(request, uid, task_id):
                queue.put_nowait(chunk)
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)
    return queue


async def _stream_queue(queue: asyncio.Queue):
    """Entrega os eventos e, no silêncio de uma etapa longa, o batimento."""
    while True:
        try:
            chunk = await asyncio.wait_for(queue.get(), PING_SECONDS)
        except TimeoutError:
            yield ": ping\n\n"
            continue
        if chunk is None:
            return
        yield chunk


async def _generation_events(request: ArticleRequest, uid: str, task_id: str = ""):
    # o id da sessão é o da tarefa, por onde o painel acompanha depois de recarregar
    session_id = task_id or str(uuid.uuid4())
    started = time.time()

    def elapsed() -> float:
        return round(time.time() - started, 2)

    yield SSEEvent(
        event="phase_update",
        phase="started",
        data={
            "session_id": session_id,
            "topic": request.topic,
            "intent": request.intent,
            "niche": request.niche,
            "message": "Pipeline iniciado",
        },
    ).to_sse()

    try:
        state: dict = {}
        async with _slots():
            await task_store.update_status(session_id, "running")
            async for node, update, state in _run_pipeline(await _initial_state(request, uid, session_id)):
                await task_store.add_progress(
                    session_id, {**_progress(node, update), "phase": update.get("current_phase", "processing")}
                )
                yield SSEEvent(
                    event="phase_update",
                    phase=update.get("current_phase", "processing"),
                    data={**_progress(node, update), "elapsed_seconds": elapsed()},
                ).to_sse()

        result = {
            "session_id": session_id,
            "elapsed_seconds": elapsed(),
            "message": "Pipeline concluído",
            **_result(state, request.topic),
            **_planning(state),
        }
        try:
            result["article_id"] = await _save_article(uid, request, state)
        except Exception as exc:
            logger.error("Artigo não gravado: %s", type(exc).__name__)
            result["warning"] = "O artigo foi gerado, mas não foi gravado no banco."
        if result.get("article_id"):
            image_url = await _attach_image(result["article_id"], result["title"], request.niche or "geral")
            if image_url:
                result["image_url"] = image_url

        await task_store.set_result(session_id, result)
        posthog_client.capture(
            distinct_id=uid,
            event="article_generation_completed",
            properties={"word_count": result["word_count"], "seo_score": result.get("score", 0)},
        )
        yield SSEEvent(event="complete", phase="done", data=result).to_sse()

    except Exception as exc:
        logger.error("Geração interrompida: %s", type(exc).__name__)
        await _refund(uid, f"Geração não concluída: {type(exc).__name__}")
        await _mark_failed(uid, request)
        await task_store.set_error(session_id, _GENERIC_ERROR)
        yield SSEEvent(
            event="error",
            phase="error",
            data={"error": _GENERIC_ERROR, "code": "GENERATION_FAILED", "elapsed_seconds": elapsed()},
        ).to_sse()


@router.post(
    "/articles/generate",
    summary="Gera um artigo com progresso por SSE",
    responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def generate_article(request: ArticleRequest, uid: str = Depends(get_current_uid)):
    await _charge(uid, f"Geração de artigo: {request.topic}")
    posthog_client.capture(
        distinct_id=uid,
        event="article_generation_started",
        properties={"niche": request.niche, "model": request.model, "mode": "sse"},
    )
    task_id = await _register_task(request, uid)
    return StreamingResponse(
        _stream_queue(_start_stream_job(request, uid, task_id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/articles/generate/sync", summary="Gera um artigo e espera o fim", response_model=ArticleResponse)
async def generate_article_sync(request: ArticleRequest, uid: str = Depends(get_current_uid)):
    await _charge(uid, f"Geração síncrona: {request.topic}")
    session_id = str(uuid.uuid4())
    started = time.time()
    try:
        state: dict = {}
        async with _slots():
            async for _node, _update, state in _run_pipeline(await _initial_state(request, uid, session_id)):
                pass
    except Exception as exc:
        logger.error("Geração interrompida: %s", type(exc).__name__)
        await _refund(uid, f"Geração não concluída: {type(exc).__name__}")
        raise api_error(502, "GENERATION_FAILED", _GENERIC_ERROR)

    result = _result(state, request.topic)
    return ArticleResponse(
        article_id=session_id,
        title=result["title"],
        topic=request.topic,
        word_count=result["word_count"],
        seo_score=result.get("score", 0.0),
        seo_review=result.get("seo_review"),
        draft_markdown=result["draft"],
        generation_time_seconds=round(time.time() - started, 2),
        model_used=llm.resolve_model("writer", request.model),
        tokens_used=0,
        approved=result.get("approved", False),
    )


# ─── Segundo plano ───────────────────────────────────────────────

async def _run_task(task_id: str, request: ArticleRequest, uid: str) -> None:
    async with _slots():
        try:
            await task_store.update_status(task_id, "running")
            await task_store.add_progress(task_id, {"phase": "started", "message": "Pipeline iniciado"})
            state: dict = {}
            async for node, update, state in _run_pipeline(await _initial_state(request, uid, task_id)):
                await task_store.add_progress(
                    task_id, {**_progress(node, update), "phase": update.get("current_phase", "processing")}
                )
        except Exception as exc:
            logger.error("Tarefa %s não concluída: %s", task_id, type(exc).__name__)
            await _refund(uid, f"Geração não concluída: {type(exc).__name__}")
            await _mark_failed(uid, request)
            await task_store.set_error(task_id, _GENERIC_ERROR)
            return

        # Gravado aqui, e não pelo navegador: a página pode ter sido fechada.
        result = {"topic": request.topic, **_result(state, request.topic), **_planning(state)}
        try:
            result["article_id"] = await _save_article(uid, request, state)
        except Exception as exc:
            logger.error("Artigo não gravado: %s", type(exc).__name__)
            result["warning"] = "O artigo foi gerado, mas não foi gravado no banco."
        await task_store.set_result(task_id, result)


async def _register_task(request: ArticleRequest, uid: str) -> str:
    task_id = str(uuid.uuid4())
    await task_store.create(task_id, topic=request.topic, niche=request.niche or "", uid=uid)
    await _mark_queued(uid, request, task_id)
    return task_id


async def _start_task(request: ArticleRequest, uid: str) -> str:
    task_id = await _register_task(request, uid)
    task = asyncio.create_task(_run_task(task_id, request, uid))
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task_id


@router.post("/articles/generate/async", summary="Gera um artigo em segundo plano")
async def generate_article_async(request: ArticleRequest, uid: str = Depends(get_current_uid)):
    await _charge(uid, f"Geração em segundo plano: {request.topic}")
    return {
        "task_id": await _start_task(request, uid),
        "status": "pending",
        "message": "Geração iniciada. Consulte GET /api/v1/articles/tasks/{task_id}.",
    }


@router.get("/articles/tasks/{task_id}", summary="Estado de uma geração em segundo plano")
async def get_task_status(task_id: str, uid: str = Depends(get_current_uid)):
    task = await task_store.get(task_id)
    if not task or task.uid != uid:
        raise api_error(404, "TASK_NOT_FOUND", "Tarefa não encontrada.")
    response = {
        "task_id": task.task_id,
        "status": task.status,
        "topic": task.topic,
        "progress": task.progress,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }
    if task.status == "done" and task.result:
        response["result"] = task.result
    elif task.status == "failed" and task.error:
        response["error"] = task.error
    return response


@router.get("/articles/tasks", summary="Gerações recentes em segundo plano")
async def list_tasks(limit: int = Query(default=20, ge=1, le=100), uid: str = Depends(get_current_uid)):
    return [
        {
            "task_id": t.task_id,
            "status": t.status,
            "topic": t.topic,
            "phase": t.progress[-1].get("phase") if t.progress else None,
            "created_at": t.created_at,
            "updated_at": t.updated_at,
        }
        for t in await task_store.list_tasks(limit, uid=uid)
    ]


@router.post("/articles/generate/bulk", summary="Gera vários artigos em segundo plano")
async def generate_article_bulk(requests: list[ArticleRequest], uid: str = Depends(get_current_uid)):
    if not 1 <= len(requests) <= BULK_MAX:
        raise api_error(422, "BULK_SIZE", f"Envie de 1 a {BULK_MAX} artigos por vez.")
    llm.ensure_configured()
    if billing_on():
        user = await get_or_create_user(uid)
        total = len(requests) * 10
        if user.balance < total:
            raise api_error(402, "INSUFFICIENT_CREDITS", f"Créditos insuficientes: necessário {total}, saldo {user.balance}.")

    tasks = []
    for request in requests:
        await check_and_deduct_credits(uid, "article_generate", f"Geração em lote: {request.topic}")
        tasks.append({"topic": request.topic, "task_id": await _start_task(request, uid)})
    return {"count": len(tasks), "tasks": tasks, "message": f"Iniciada a geração de {len(tasks)} artigos."}


# ─── WordPress e modelos ─────────────────────────────────────────

@router.post(
    "/wordpress/test",
    summary="Testa uma conexão WordPress sem guardar as credenciais",
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
)
async def test_wordpress_connection(request: WPConnectionRequest, uid: str = Depends(get_current_uid)):
    try:
        await check_url(request.wp_url)
    except BlockedAddress as exc:
        raise api_error(400, "WP_URL_BLOCKED", str(exc))
    client = WordPressClient(request.wp_url, request.wp_user, request.wp_app_password)
    try:
        return await client.test_connection()
    except WordPressError as exc:
        raise api_error(exc.status, exc.code, str(exc))


_MODEL_INFO = {
    "gemini-2.5-pro": ("Gemini 2.5 Pro", "Mais qualidade, mais lento.", "premium", 5, "slow"),
    "gemini-2.5-flash": ("Gemini 2.5 Flash", "Equilíbrio entre qualidade e velocidade.", "standard", 2, "fast"),
    "gemini-2.5-flash-lite": ("Gemini 2.5 Flash Lite", "Mais rápido e barato.", "economy", 1, "fastest"),
    "gemini-2.0-flash": ("Gemini 2.0 Flash", "Geração anterior.", "standard", 1, "fast"),
    "gemini-2.0-flash-lite": ("Gemini 2.0 Flash Lite", "Geração anterior, econômica.", "economy", 1, "fastest"),
}


@router.get("/models", summary="Modelos que o pedido pode escolher")
async def list_models(uid: str = Depends(get_current_uid)):
    settings = get_settings()
    default = settings.writer_model or settings.llm_model
    models = []
    for model_id in ALLOWED_MODELS:
        name, description, tier, multiplier, speed = _MODEL_INFO[model_id]
        models.append({
            "id": model_id, "name": name, "description": description, "tier": tier,
            "credit_multiplier": multiplier, "speed": speed, "default": model_id == default,
        })
    return {"models": models, "default": default}


@router.get("/site/knowledge", summary="Artigos e categorias publicados no site")
async def get_site_knowledge(
    wp_url: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    uid: str = Depends(get_current_uid),
):
    site_url = (wp_url or await _saved_wp_url(uid)).strip()
    empty = {"site_url": site_url, "articles": [], "categories": [], "total_articles": 0, "total_categories": 0}
    if not site_url:
        return {**empty, "message": "Nenhum site conectado."}
    try:
        await check_url(site_url)
    except BlockedAddress as exc:
        raise api_error(400, "WP_URL_BLOCKED", str(exc))

    sitemap = SitemapService(site_url)
    articles = await sitemap.get_published_articles(limit)
    categories = await sitemap.get_categories()
    return {
        "site_url": site_url,
        "articles": articles,
        "categories": categories,
        "total_articles": len(articles),
        "total_categories": len(categories),
    }
