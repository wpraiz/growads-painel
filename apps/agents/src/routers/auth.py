"""
Entrada do modo local: primeiro acesso, login, sessão atual e saída.
Contrato descrito em `docs/api-auth.md`.
"""

import asyncio
import hmac
import logging
import re
import secrets
import time

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from auth import auth_mode, get_current_uid, load_session
from core.config import get_settings
from core.errors import api_error
from core.security import attempts, hash_password, sign_token, verify_password
from db import get_session
from models import LocalSession, LocalUser

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)

PASSWORD_MIN = 10
PASSWORD_MAX = 128
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

# (limite em 15 minutos) por e-mail e origem, por origem e por e-mail.
LIMIT_PAIR, LIMIT_IP, LIMIT_EMAIL = 5, 20, 50

# Conferir um hash mesmo sem conta, para o tempo de resposta não revelar o e-mail.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValueError("Informe um e-mail válido.")
    return value


class SetupRequest(BaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    name: str = Field(default="", max_length=100)
    setup_token: str = Field(default="", max_length=256)

    _email = field_validator("email")(_normalize_email)


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=1, max_length=PASSWORD_MAX)

    _email = field_validator("email")(_normalize_email)


def _public(user: LocalUser) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "role": "owner"}


def _require_local() -> None:
    if auth_mode() != "local":
        raise api_error(404, "AUTH_NOT_LOCAL", "Esta rota só existe com AUTH_MODE=local.")


def _require_json(request: Request) -> None:
    # Sem isso, outro site poderia enviar o pedido sem o navegador perguntar antes (CORS).
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise api_error(415, "JSON_REQUIRED", "Envie o corpo como application/json.")


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _reserve(limits: list[tuple[tuple, int]]) -> None:
    wait = attempts.reserve(limits)
    if wait:
        raise api_error(
            429, "TOO_MANY_ATTEMPTS",
            f"Muitas tentativas. Espere {max(1, round(wait / 60))} minuto(s) e tente de novo.",
            {"Retry-After": str(wait)},
        )


async def _has_user() -> bool:
    async with get_session() as db:
        return bool(await db.scalar(select(func.count()).select_from(LocalUser)))


async def _open_session(user: LocalUser) -> dict:
    now = int(time.time())
    expires_at = now + max(1, get_settings().session_ttl_hours) * 3600
    session_id = secrets.token_urlsafe(32)
    async with get_session() as db:
        await db.execute(delete(LocalSession).where(LocalSession.expires_at <= now))
        db.add(LocalSession(id=session_id, user_id=user.id, expires_at=expires_at))
    return {
        "token": sign_token(user.id, session_id, expires_at),
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": _public(user),
    }


@router.get("/status")
async def status():
    """O que a tela de entrada precisa saber. Não exige login."""
    local = auth_mode() == "local"
    settings = get_settings()
    return {
        "mode": auth_mode(),
        "setup_required": local and not await _has_user(),
        "setup_token_required": local and bool(settings.setup_token or settings.is_production),
        "password_min_length": PASSWORD_MIN,
    }


@router.post("/setup", status_code=201)
async def setup(body: SetupRequest, request: Request):
    """Cria a conta dona. Funciona uma única vez."""
    _require_local()
    _require_json(request)
    settings = get_settings()
    if await _has_user():
        raise api_error(409, "SETUP_ALREADY_DONE", "A conta dona já existe. Faça login.")
    if settings.is_production and not settings.setup_token:
        raise api_error(403, "SETUP_TOKEN_REQUIRED", "Em produção defina SETUP_TOKEN antes do primeiro acesso.")
    if settings.setup_token:
        key = ("setup", _client_ip(request))
        _reserve([(key, LIMIT_PAIR)])
        if not hmac.compare_digest(body.setup_token.encode(), settings.setup_token.encode()):
            raise api_error(403, "SETUP_TOKEN_INVALID", "Código de primeiro acesso incorreto.")
        attempts.release(key)

    password_hash = await asyncio.to_thread(hash_password, body.password)
    user = LocalUser(email=body.email, name=body.name.strip(), password_hash=password_hash, owner_slot=1)
    try:
        async with get_session() as db:
            db.add(user)
    except IntegrityError:
        raise api_error(409, "SETUP_ALREADY_DONE", "A conta dona já existe. Faça login.")
    logger.info("Conta dona criada")
    return await _open_session(user)


@router.post("/login")
async def login(body: LoginRequest, request: Request):
    _require_local()
    _require_json(request)
    ip = _client_ip(request)
    pair, by_ip, by_email = ("pair", body.email, ip), ("ip", ip), ("email", body.email)
    _reserve([(pair, LIMIT_PAIR), (by_ip, LIMIT_IP), (by_email, LIMIT_EMAIL)])

    async with get_session() as db:
        user = (await db.execute(select(LocalUser).where(LocalUser.email == body.email))).scalar_one_or_none()
    stored = user.password_hash if user else _DUMMY_HASH
    valid = await asyncio.to_thread(verify_password, body.password, stored)
    if not user or not valid:
        raise api_error(401, "INVALID_CREDENTIALS", "E-mail ou senha incorretos.")

    attempts.clear(pair)
    attempts.release(by_ip)
    attempts.release(by_email)
    return await _open_session(user)


@router.get("/me")
async def me(uid: str = Depends(get_current_uid)):
    if auth_mode() != "local":
        return {"id": uid, "email": None, "name": "", "role": "user"}
    async with get_session() as db:
        user = await db.get(LocalUser, uid)
    if not user:
        raise api_error(401, "NOT_AUTHENTICATED", "Faça login para continuar.")
    return _public(user)


@router.post("/logout", status_code=204)
async def logout(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    """Encerra a sessão deste token."""
    _require_local()
    found = await load_session(credentials.credentials) if credentials else None
    if not found:
        raise api_error(401, "NOT_AUTHENTICATED", "Faça login para continuar.", {"WWW-Authenticate": "Bearer"})
    async with get_session() as db:
        await db.execute(delete(LocalSession).where(LocalSession.id == found[1]))
    return Response(status_code=204)
