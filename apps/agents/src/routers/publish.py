"""
GrowAds Painel — Publish Router
=======================================
Publicação no WordPress com as credenciais guardadas no banco.

    POST /api/v1/publish        publica (com imagem de destaque, se pedido)
    POST /api/v1/publish/image  só gera e guarda a imagem
"""

import asyncio
import html
import logging
import re
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import NotConfigured, api_error
from db import get_session, get_session_dep
from models import Article, WPCredentials
from schemas import SimplePublishRequest, PublishResponse, ErrorResponse, GenerateImageRequest, GenerateImageResponse
from services import llm
from services.wordpress import WordPressClient, WordPressError
from services.analytics import posthog_client
from services.credit_service import check_and_deduct_credits, refund_credits
from services.image_gen import generate_featured_image
from services.storage import read_stored_image, upload_image, uses_supabase
from services.telemetry import log_operation
from services.url_validation import BlockedAddress, InsecureAddress, check_secure, check_url
from auth import get_current_uid
import crypto

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["publish"])


def _slugify(text: str) -> str:
    """Generate a URL-safe slug from text."""
    import unicodedata
    text = unicodedata.normalize("NFD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text[:60]


def _same_address(a: str, b: str) -> bool:
    return bool(a) and a.strip().rstrip("/").lower() == b.strip().rstrip("/").lower()


def _has_text(content: str) -> bool:
    return bool(html.unescape(re.sub(r"<[^>]*>", "", content)).strip())


@router.post(
    "/publish/image",
    summary="Gera a imagem de destaque de um artigo",
    response_model=GenerateImageResponse,
    responses={402: {"model": ErrorResponse}, 502: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def generate_article_image(request: GenerateImageRequest, uid: str = Depends(get_current_uid)):
    """Gera e guarda a imagem, para mostrar antes de publicar."""
    llm.ensure_configured()
    await check_and_deduct_credits(uid, "image_generate", f"Geração de imagem: {request.title[:60]}")
    try:
        image_bytes = await generate_featured_image(title=request.title)
        slug = _slugify(request.title) or "featured"
        return GenerateImageResponse(image_url=await upload_image(image_bytes, f"{slug}-featured.png"))
    except Exception as exc:
        logger.error("Imagem não gerada: %s", type(exc).__name__)
        await refund_credits(uid, "image_generate", f"Imagem não gerada: {type(exc).__name__}")
        message = str(exc) if isinstance(exc, (llm.LLMError, ValueError)) else "Não foi possível gerar a imagem."
        raise api_error(502, "IMAGE_GEN_FAILED", message)


async def _send_media(client: WordPressClient, image_bytes: bytes, filename: str) -> tuple[int, list[str]]:
    """`(id na mídia do WordPress, avisos)`."""
    try:
        return (await client.upload_media_full(image_bytes, filename))["id"], []
    except WordPressError as exc:
        return 0, [f"A imagem não foi para a mídia do WordPress: {exc}"]


async def _featured_image(uid: str, title: str, client: WordPressClient) -> tuple[str, int, list[str]]:
    """Devolve `(url guardada, id na mídia do WordPress, avisos)`. Nunca impede a publicação."""
    try:
        llm.ensure_configured()
        await check_and_deduct_credits(uid, "image_generate", "Imagem de destaque")
    except NotConfigured as exc:
        return "", 0, [f"Sem imagem: {exc.message}"]
    except HTTPException:
        return "", 0, ["Sem imagem: créditos insuficientes."]

    image_url, media_id, warnings = "", 0, []
    try:
        image_bytes = await generate_featured_image(title=title)
        filename = f"{_slugify(title) or 'featured'}-featured.png"
        image_url = await upload_image(image_bytes, filename)
        media_id, warnings = await _send_media(client, image_bytes, filename)
    except Exception as exc:
        logger.warning("Imagem de destaque não gerada: %s", type(exc).__name__)
        warnings.append("Sem imagem: não foi possível gerar.")
        await refund_credits(uid, "image_generate", "Imagem não gerada")
    return image_url, media_id, warnings


# Envios em andamento por artigo, neste processo: a trava e quantos pedidos contam com ela.
_turns: dict[tuple[str, str], list] = {}


@asynccontextmanager
async def _article_turn(uid: str, article_id: str):
    """Um envio por artigo de cada vez: o segundo espera e encontra o post que o primeiro criou."""
    if not article_id:
        yield
        return
    key = (uid, article_id)
    turn = _turns.setdefault(key, [asyncio.Lock(), 0])
    turn[1] += 1
    try:
        async with turn[0]:
            yield
    finally:
        turn[1] -= 1
        if not turn[1]:
            _turns.pop(key, None)


async def _own_article(db: AsyncSession, uid: str, article_id: str) -> Article | None:
    return (
        await db.execute(select(Article).where(Article.id == article_id, Article.user_id == uid))
    ).scalar_one_or_none()


async def _known_post(uid: str, article_id: str) -> tuple[int | None, str, str]:
    """O post que o artigo já tem, como a API guardou: número, site e capa mandada. Só vale artigo da própria pessoa."""
    if not article_id:
        return None, "", ""
    async with get_session() as db:
        article = await _own_article(db, uid, article_id)
        if not article or not article.wp_post_id:
            return None, "", ""
        meta = article.metadata_ or {}
        return article.wp_post_id, str(meta.get("wpSite") or ""), str(meta.get("wpImage") or "")


async def _remember_post(uid: str, article_id: str, result: dict, site_url: str, cover: str | None) -> None:
    """
    Guarda o post no artigo antes de liberar a vez, sem depender do navegador de quem enviou.
    `cover` é a capa que o post recebeu daqui: vazio = nenhuma (post novo); None = a que já estava.
    """
    if not article_id:
        return
    try:
        async with get_session() as db:
            article = await _own_article(db, uid, article_id)
            if not article:
                return
            article.wp_post_id = result["post_id"]
            if result.get("link"):
                article.wp_link = result["link"]
            meta = {**(article.metadata_ or {}), "wpSite": site_url, "wpStatus": result["status"]}
            if cover is not None:
                meta["wpImage"] = cover
            article.metadata_ = meta
    except Exception as exc:  # o post já existe no site: o envio não vira erro por causa do registro
        logger.warning("Post não registrado no artigo: %s", type(exc).__name__)


@router.post(
    "/publish",
    summary="Publica um artigo no WordPress conectado",
    response_model=PublishResponse,
    responses={
        400: {"model": ErrorResponse, "description": "WordPress não conectado ou endereço recusado"},
        422: {"model": ErrorResponse, "description": "Artigo sem texto"},
        401: {"model": ErrorResponse, "description": "Credencial recusada pelo WordPress"},
        409: {
            "model": ErrorResponse,
            "description": "O post está no ar ou agendado, e o envio de rascunho mudaria isso; "
            "ou o post que o painel dava como publicado não está mais no ar",
        },
        502: {"model": ErrorResponse, "description": "O WordPress não respondeu como esperado"},
    },
)
async def publish_to_wordpress(
    request: SimplePublishRequest,
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """
    As credenciais saem do banco e são decifradas aqui; nada sensível vem do navegador.
    A capa é a de `image_url`, a mesma que o editor mostra. Sem ela, `generate_image`
    (padrão) gera uma.

    Com `wp_post_id` e `wp_site` iguais ao site conectado, o post é atualizado em vez
    de criado de novo. Um envio de rascunho não tira do ar um post publicado nem cancela
    o agendamento de um post agendado. Com `wp_status` igual a `publish`, publicar é atualizar
    o post que está no ar: se ele não está, o envio é recusado e nada muda no site.

    Com `article_id`, passa um envio do artigo de cada vez, e um pedido sem `wp_post_id` usa o post
    que o artigo já tem. Assim uma aba aberta antes do primeiro envio não cria um segundo post.
    """
    if not _has_text(request.content):
        raise api_error(422, "EMPTY_CONTENT", "O artigo está sem texto. Escreva ou gere o texto antes de enviar.")
    creds = (
        await session.execute(select(WPCredentials).where(WPCredentials.tenant_id == uid))
    ).scalar_one_or_none()
    if not creds or not creds.wp_app_password_encrypted:
        raise api_error(400, "WP_NOT_CONFIGURED", "WordPress não conectado. Conecte o site em Sites.")
    try:
        password = crypto.decrypt(creds.wp_app_password_encrypted)
    except ValueError:
        raise api_error(400, "WP_DECRYPT_ERROR", "Não foi possível ler a senha guardada. Conecte o site de novo.")
    try:
        await check_url(creds.wp_url)  # o DNS pode ter mudado desde o cadastro
        await check_secure(creds.wp_url)
    except InsecureAddress as exc:
        raise api_error(400, "WP_HTTP_INSECURE", str(exc))
    except BlockedAddress as exc:
        raise api_error(400, "WP_URL_BLOCKED", str(exc))

    async with _article_turn(uid, request.article_id):
        return await _send(request, uid, creds, password)


async def _send(request: SimplePublishRequest, uid: str, creds: WPCredentials, password: str) -> PublishResponse:
    client = WordPressClient(creds.wp_url, creds.wp_user, password)
    existing, notes = None, []
    post_id, post_site, from_article = request.wp_post_id, request.wp_site, False
    # O que a API guardou no artigo vale mais que a memória da aba: ela pode ter sido aberta antes
    # do primeiro envio, enviar junto com outra, ou lembrar de um post que já foi trocado.
    known_id, known_site, known_cover = await _known_post(uid, request.article_id)
    if known_id and known_id != post_id and _same_address(known_site, creds.wp_url):
        post_id, post_site, from_article = known_id, known_site, True
    try:
        # O número do post só vale no site em que ele foi criado.
        if post_id and _same_address(post_site, creds.wp_url):
            existing = await client.find_post(post_id)
            if existing and existing["status"] == "trash":
                existing = None
                notes.append("O post anterior está na lixeira do WordPress: criei um novo.")
    except WordPressError as exc:
        logger.warning("Publicação recusada: %s", exc.code)
        raise api_error(exc.status, exc.code, str(exc))
    if existing and from_article:
        notes.append("Este artigo já tinha um post no site: atualizei o mesmo post, em vez de criar outro.")
    # "Atualizar no site": o painel diz que deixou este post no ar. Se ele não está mais no ar aqui
    # (outro site conectado, apagado, voltou a rascunho), nada é publicado sem a pessoa escolher.
    if request.status == "publish" and request.wp_status == "publish" and not (existing and existing["status"] == "publish"):
        raise api_error(
            409, "WP_POST_NOT_LIVE",
            "O post publicado deste artigo não está mais no ar no site conectado, e nada foi enviado. "
            "Escolha de novo como enviar: rascunho ou Publicar agora.",
        )
    if existing and existing["status"] in ("publish", "private") and request.status != "publish":
        raise api_error(
            409, "WP_POST_IS_LIVE",
            "Este post já está publicado. Para atualizar, escolha Publicar agora. "
            "Para tirar do ar, mude para rascunho no WordPress.",
        )
    if existing and existing["status"] == "future" and request.status == "draft":
        raise api_error(
            409, "WP_POST_IS_SCHEDULED",
            "Este post está agendado no WordPress. Para atualizar mantendo o agendamento, escolha Agendar "
            "e confirme a data. Para cancelar o agendamento, mude para rascunho no WordPress.",
        )

    image_url, media_id, warnings = "", 0, []
    # Post que já tem capa fica com ela, a não ser que a do painel tenha mudado desde o último envio.
    has_cover = bool(existing and existing["featured_media"])
    changed = (
        bool(request.image_url)
        and request.wp_image_url is not None
        and request.image_url != request.wp_image_url
    )
    if not has_cover or changed:
        stored = await read_stored_image(request.image_url) if request.image_url else None
        if stored:
            image_url = request.image_url
            media_id, warnings = await _send_media(client, *stored)
        elif request.generate_image and not has_cover:
            if request.image_url:
                notes.append("A capa do painel não foi encontrada: gerei outra.")
            image_url, media_id, warnings = await _featured_image(uid, request.title, client)
        elif request.image_url:
            notes.append("A capa do painel não foi encontrada e não foi enviada.")

    fields = dict(
        title=request.title,
        html_content=request.content,
        slug=request.slug,
        status=request.status,
        seo_title=request.seo_title,
        seo_desc=request.seo_desc,
        # Só um endereço público serve para o site buscar a imagem sozinho.
        image_url=image_url if uses_supabase() else "",
        scheduled_date=request.scheduled_date,
        featured_media=media_id,
    )
    try:
        if existing:
            result = await client.update_post(post_id, current_status=existing["status"], **fields)
        else:
            result = await client.publish_draft(**fields)
    except WordPressError as exc:
        logger.warning("Publicação recusada: %s", exc.code)
        raise api_error(exc.status, exc.code, str(exc))

    sent_cover = image_url if result.pop("featured_set") else ""
    # A aba que não sabia do post também não sabe da capa que ele já recebeu daqui.
    result["wp_image_url"] = sent_cover or (known_cover if existing and from_article else "")
    await log_operation(uid, "article_publish", "wordpress", metadata={"post_id": result["post_id"]})
    result["image_url"] = image_url
    result["site_url"] = creds.wp_url
    result["updated"] = bool(existing)
    await _remember_post(uid, request.article_id, result, creds.wp_url, sent_cover or (None if existing else ""))
    result["warnings"] = notes + warnings + result["warnings"]
    creds.is_connected = True
    posthog_client.capture(
        distinct_id=uid,
        event="article_published",
        properties={"status": request.status, "has_image": bool(image_url)},
    )
    return PublishResponse(**result)
