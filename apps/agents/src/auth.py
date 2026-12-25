"""
Quem está chamando. Os roteadores usam `Depends(get_current_uid)`.

`AUTH_MODE=local` (padrão): `Authorization: Bearer <token de sessão>` emitido
por `/api/v1/auth/login`.
`AUTH_MODE=firebase`: `Authorization: Bearer <Firebase ID token>`.
"""

import asyncio
import logging
import time

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from core.config import get_settings
from core.errors import api_error
from core.security import get_auth_secret, read_token
from db import get_session
from models import LocalSession, LocalUser

logger = logging.getLogger(__name__)

_bearer = HTTPBearer(auto_error=False)
_firebase_app = None


def auth_mode() -> str:
    return get_settings().auth_mode.strip().lower()


def validate_auth_config() -> None:
    """Recusa subir com autenticação mal configurada."""
    settings = get_settings()
    mode = auth_mode()
    if mode == "local":
        get_auth_secret(settings)
    elif mode == "firebase":
        if not settings.firebase_project_id:
            raise RuntimeError("AUTH_MODE=firebase exige FIREBASE_PROJECT_ID.")
        _init_firebase()
    else:
        raise RuntimeError("AUTH_MODE precisa ser 'local' ou 'firebase'.")


def _init_firebase():
    global _firebase_app
    if _firebase_app is None:
        import firebase_admin
        from firebase_admin import credentials

        settings = get_settings()
        path = settings.firebase_service_account_key
        credential = credentials.Certificate(path) if path else credentials.ApplicationDefault()
        _firebase_app = firebase_admin.initialize_app(
            credential, {"projectId": settings.firebase_project_id}
        )
    return _firebase_app


def _unauthorized(message: str = "Faça login para continuar."):
    return api_error(401, "NOT_AUTHENTICATED", message, {"WWW-Authenticate": "Bearer"})


async def _verify_firebase(token: str) -> str:
    try:
        from firebase_admin import auth as firebase_auth

        app = _init_firebase()
        decoded = await asyncio.to_thread(firebase_auth.verify_id_token, token, app)
    except Exception as exc:
        logger.warning("Token do Firebase recusado: %s", type(exc).__name__)
        raise _unauthorized("Sessão inválida ou vencida. Faça login de novo.")
    uid = decoded.get("uid")
    if not uid:
        raise _unauthorized("Sessão inválida.")
    return uid


async def load_session(token: str) -> tuple[LocalUser, str] | None:
    """Confere assinatura, validade e se a sessão não foi encerrada."""
    body = read_token(token)
    if not body:
        return None
    async with get_session() as db:
        row = (
            await db.execute(
                select(LocalUser, LocalSession)
                .join(LocalSession, LocalSession.user_id == LocalUser.id)
                .where(LocalSession.id == body["sid"], LocalUser.id == body["sub"])
            )
        ).first()
    if not row or row[1].expires_at <= time.time():
        return None
    return row[0], row[1].id


async def get_current_uid(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)
) -> str:
    """Id do usuário autenticado, ou 401."""
    if not credentials:
        raise _unauthorized()
    if auth_mode() == "firebase":
        uid = await _verify_firebase(credentials.credentials)
    else:
        found = await load_session(credentials.credentials)
        if not found:
            raise _unauthorized("Sessão inválida ou vencida. Faça login de novo.")
        uid = found[0].id
    request.state.uid = uid
    return uid
