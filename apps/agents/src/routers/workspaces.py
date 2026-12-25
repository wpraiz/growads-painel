"""
GrowAds Painel — Workspaces Router
========================================
Workspaces de cada usuário.
"""

import logging
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends
from sqlalchemy import select, update
from pydantic import BaseModel, Field

from core.errors import api_error
from db import get_session
from models import Article, Workspace
from auth import get_current_uid
from services.analytics import posthog_client
from services.url_validation import BlockedAddress, check_url
import crypto

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])

# ─── Schemas ────────────────────────────────────────────────────────

class WorkspaceCreate(BaseModel):
    name: str = Field(default="Novo Workspace")
    domain: str = Field(default="")
    logo_url: Optional[str] = None
    niche: str = Field(default="")
    audience: str = Field(default="")
    tone: List[str] = Field(default=["Profissional"])
    competitors: List[str] = Field(default=[])
    wp_url: Optional[str] = None
    wp_user: Optional[str] = None
    wp_app_password: Optional[str] = None
    is_default: bool = Field(default=False)

class WorkspaceUpdate(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    logo_url: Optional[str] = None
    niche: Optional[str] = None
    audience: Optional[str] = None
    tone: Optional[List[str]] = None
    competitors: Optional[List[str]] = None
    wp_url: Optional[str] = None
    wp_user: Optional[str] = None
    wp_app_password: Optional[str] = None
    is_default: Optional[bool] = None

async def _protect(values: dict) -> dict:
    """Confere o endereço do site e cifra a senha de aplicativo antes de gravar."""
    if values.get("wp_url"):
        values["wp_url"] = values["wp_url"].strip().rstrip("/")
        try:
            await check_url(values["wp_url"])
        except BlockedAddress as exc:
            raise api_error(400, "WP_URL_BLOCKED", str(exc))
    password = values.get("wp_app_password")
    if password is not None:
        if password.startswith("••"):
            del values["wp_app_password"]  # a tela devolveu a máscara
        elif password:
            values["wp_app_password"] = crypto.encrypt(password)
    return values


def _require_password_again(ws: Workspace, values: dict) -> None:
    """A senha guardada só vale para o mesmo endereço e usuário."""
    if not ws.wp_app_password or "wp_app_password" in values:
        return
    moved = any(
        values.get(field) is not None and values[field] != (getattr(ws, field) or "").rstrip("/")
        for field in ("wp_url", "wp_user")
    )
    if moved:
        raise api_error(
            400, "WP_PASSWORD_REQUIRED", "O endereço ou o usuário mudou: digite a senha de aplicativo de novo."
        )


async def _clear_default(session, uid: str) -> None:
    """Só um workspace por pessoa é o padrão."""
    await session.execute(update(Workspace).where(Workspace.owner_id == uid).values(is_default=False))


async def _owned(session, workspace_id: str, uid: str) -> Workspace:
    try:
        key = uuid.UUID(workspace_id)
    except ValueError:
        raise api_error(404, "WORKSPACE_NOT_FOUND", "Workspace não encontrado.")
    ws = (
        await session.execute(select(Workspace).where(Workspace.id == key, Workspace.owner_id == uid))
    ).scalar_one_or_none()
    if not ws:
        raise api_error(404, "WORKSPACE_NOT_FOUND", "Workspace não encontrado.")
    return ws


# ─── Endpoints ──────────────────────────────────────────────────────

@router.get("")
async def list_workspaces(uid: str = Depends(get_current_uid)):
    """List all workspaces for the current user."""
    async with get_session() as session:
        stmt = (
            select(Workspace)
            .where(Workspace.owner_id == uid)
            .order_by(Workspace.is_default.desc(), Workspace.created_at.asc())
        )
        result = await session.execute(stmt)
        workspaces = result.scalars().all()
        return [w.to_dict() for w in workspaces]

@router.post("")
async def create_workspace(data: WorkspaceCreate, uid: str = Depends(get_current_uid)):
    """Create a new workspace."""
    values = await _protect(data.model_dump())
    async with get_session() as session:
        # Check if it's the first workspace to auto-set is_default
        stmt = select(Workspace).where(Workspace.owner_id == uid).limit(1)
        existing = await session.execute(stmt)
        is_first = existing.scalar_one_or_none() is None

        values["is_default"] = True if is_first else data.is_default
        if values["is_default"]:
            await _clear_default(session, uid)
        new_ws = Workspace(owner_id=uid, **values)
        session.add(new_ws)
        await session.commit()
        await session.refresh(new_ws)

        posthog_client.capture(
            distinct_id=uid,
            event="workspace_created",
            properties={
                "has_wp_url": bool(data.wp_url),
                "has_niche": bool(data.niche),
                "is_first": is_first,
            },
        )

        return new_ws.to_dict()

@router.put("/{workspace_id}")
async def update_workspace(workspace_id: str, data: WorkspaceUpdate, uid: str = Depends(get_current_uid)):
    """Update an existing workspace."""
    values = await _protect(data.model_dump(exclude_unset=True))
    async with get_session() as session:
        ws = await _owned(session, workspace_id, uid)
        _require_password_again(ws, values)
        if values.get("is_default"):
            await _clear_default(session, uid)
        for key, value in values.items():
            if value is None and not Workspace.__table__.columns[key].nullable:
                continue
            setattr(ws, key, value)
        await session.commit()
        await session.refresh(ws)
        return ws.to_dict()


@router.delete("/{workspace_id}")
async def delete_workspace(workspace_id: str, uid: str = Depends(get_current_uid)):
    """Delete a workspace."""
    async with get_session() as session:
        ws = await _owned(session, workspace_id, uid)
        # Os artigos ficam, sem workspace.
        await session.execute(update(Article).where(Article.workspace_id == ws.id).values(workspace_id=None))
        await session.delete(ws)
        await session.commit()
        return {"success": True}
