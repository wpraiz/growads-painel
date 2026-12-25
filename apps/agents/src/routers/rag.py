"""
Base de conhecimento da marca.

No PostgreSQL a busca é por semelhança (pgvector). No SQLite, sem pgvector,
a busca é por texto e funciona sem modelo configurado.
"""

import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import get_current_uid
from core.errors import api_error
from db import get_session_dep, is_sqlite
from models import BrandKnowledge
from schemas import (
    BrandKnowledgeIngestRequest, BrandKnowledgeIngestResponse,
    BrandKnowledgeQueryResponse, BrandKnowledgeMatch,
)
from services import llm

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])


async def _embedding(text: str) -> list[float]:
    llm.ensure_configured()
    try:
        vector = await llm.embed(text)
    except Exception as exc:
        logger.error("Embedding não gerado: %s", type(exc).__name__)
        vector = None
    if not vector:
        raise api_error(502, "EMBEDDING_FAILED", "O modelo não gerou o embedding.")
    return vector


@router.post("/ingest", response_model=BrandKnowledgeIngestResponse)
async def ingest_knowledge(
    request: BrandKnowledgeIngestRequest,
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Guarda um texto na base de quem está logado."""
    text = request.content[:5000]
    embedding = await _embedding(text) if llm.is_configured() or not is_sqlite() else None
    entry = BrandKnowledge(
        tenant_id=uid,
        content=request.content,
        embedding=embedding,
        source_url=request.source_url,
        metadata_json=request.metadata_json,
    )
    session.add(entry)
    await session.flush()
    return BrandKnowledgeIngestResponse(
        id=str(entry.id), status="success", tokens=len(text) // 4 if embedding else 0
    )


@router.get("/search", response_model=BrandKnowledgeQueryResponse)
async def search_knowledge(
    q: str,
    limit: int = Query(default=3, ge=1, le=20),
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Busca só na base de quem está logado."""
    if not q or len(q.strip()) < 3:
        raise api_error(400, "QUERY_TOO_SHORT", "Busque com pelo menos 3 caracteres.")

    if is_sqlite():
        words = [w for w in q.lower().split() if len(w) > 2] or [q.strip().lower()]
        rows = (
            await session.execute(select(BrandKnowledge).where(BrandKnowledge.tenant_id == uid))
        ).scalars().all()
        scored = sorted(
            ((sum(w in row.content.lower() for w in words) / len(words), row) for row in rows),
            key=lambda pair: pair[0], reverse=True,
        )
        found = [(row, score) for score, row in scored if score > 0][:limit]
    else:
        vector = await _embedding(q)
        distance = BrandKnowledge.embedding.cosine_distance(vector)
        result = await session.execute(
            select(BrandKnowledge, (1 - distance).label("similarity"))
            .where(BrandKnowledge.tenant_id == uid, BrandKnowledge.embedding.is_not(None))
            .order_by(distance)
            .limit(limit)
        )
        found = [(row[0], float(row[1])) for row in result if float(row[1]) > 0.6]

    return BrandKnowledgeQueryResponse(
        query=q,
        results=[
            BrandKnowledgeMatch(id=str(row.id), content=row.content, source_url=row.source_url, similarity=score)
            for row, score in found
        ],
    )
