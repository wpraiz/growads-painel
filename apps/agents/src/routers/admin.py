"""
Auditoria e resumo de uso. Cada pessoa vê só o que é dela.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select

from auth import get_current_uid
from db import get_session
from models import Article, AuditLog

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/audit-logs")
async def get_audit_logs(limit: int = Query(default=50, ge=1, le=200), uid: str = Depends(get_current_uid)):
    """Operações de IA recentes de quem está logado."""
    async with get_session() as session:
        result = await session.execute(
            select(AuditLog)
            .where(AuditLog.firebase_uid == uid)
            .order_by(desc(AuditLog.created_at))
            .limit(limit)
        )
        return [log.to_dict() for log in result.scalars().all()]


@router.get("/system-stats")
async def get_system_stats(uid: str = Depends(get_current_uid)):
    """Números contados no banco. Sem avaliação registrada, a média vem nula."""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    async with get_session() as session:
        operations, tokens = (
            await session.execute(
                select(func.count(), func.coalesce(func.sum(AuditLog.tokens_consumed), 0))
                .where(AuditLog.firebase_uid == uid, AuditLog.created_at >= since)
            )
        ).one()
        reviews = (
            await session.execute(select(Article.seo_review).where(Article.user_id == uid))
        ).scalars().all()
    scores = [r["score"] for r in reviews if isinstance(r, dict) and isinstance(r.get("score"), (int, float))]
    return {
        "total_operations_24h": operations,
        "tokens_consumed_24h": tokens,
        "avg_seo_score": round(sum(scores) / len(scores), 1) if scores else None,
    }
