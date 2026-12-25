"""
GrowAds Painel — Articles CRUD Router
============================================
Artigos gerados de cada usuário.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from models import Article
from db import get_session
from auth import get_current_uid
from core.errors import api_error
from schemas import ErrorResponse
from taskstore import task_store


router = APIRouter(prefix="/api/v1/articles", tags=["articles_crud"])

# Tempo para o pedido de geração chegar e registrar a tarefa no artigo.
_WITHOUT_TASK = timedelta(minutes=2)


# ─── Schemas ─────────────────────────────────────────────────────

class SeoReviewSchema(BaseModel):
    score: int
    fidelity: int
    seo_adherence: int
    tone_match: int
    readability: int
    originality: int
    quality: int
    feedback: str
    approved: bool

class ArticleBase(BaseModel):
    title: str = ""
    keyword: str = ""
    generation_status: str = "idle"
    generation_type: str = "one_shot"
    editorial_status: str = "draft"
    folder: Optional[str] = None
    html_content: Optional[str] = None
    metadata_: Optional[Dict[str, Any]] = Field(None, alias="metadata")
    seo_review: Optional[Dict[str, Any]] = None
    current_phase: Optional[str] = None
    error_message: Optional[str] = None
    image_url: Optional[str] = None
    wp_post_id: Optional[int] = None
    wp_link: Optional[str] = None
    async_task_id: Optional[str] = None
    research_data: Optional[Dict[str, Any]] = None
    keyword_brief: Optional[Dict[str, Any]] = None
    article_outline: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(populate_by_name=True)

class ArticleCreate(ArticleBase):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    created_by: str = "user"

class ArticleUpdate(BaseModel):
    title: Optional[str] = None
    keyword: Optional[str] = None
    generation_status: Optional[str] = None
    generation_type: Optional[str] = None
    editorial_status: Optional[str] = None
    folder: Optional[str] = None
    html_content: Optional[str] = None
    metadata_: Optional[Dict[str, Any]] = Field(None, alias="metadata")
    seo_review: Optional[Dict[str, Any]] = None
    current_phase: Optional[str] = None
    error_message: Optional[str] = None
    image_url: Optional[str] = None
    wp_post_id: Optional[int] = None
    wp_link: Optional[str] = None
    async_task_id: Optional[str] = None
    research_data: Optional[Dict[str, Any]] = None
    keyword_brief: Optional[Dict[str, Any]] = None
    article_outline: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(populate_by_name=True)

class ArticleResponse(ArticleBase):
    id: str
    user_id: Optional[str] = None
    created_by: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


async def _close_lost_task(article: Article) -> None:
    """
    Artigo "Gerando" por uma tarefa que a API não conhece mais (ela reiniciou):
    ninguém vai terminá-lo, então vira interrompido e pode ser gerado de novo.
    """
    if article.generation_status != "generating":
        return
    if article.async_task_id:
        if await task_store.get(article.async_task_id):
            return
    else:
        since = article.updated_at or article.created_at
        if since and datetime.now(timezone.utc) - since.replace(tzinfo=since.tzinfo or timezone.utc) < _WITHOUT_TASK:
            return
    article.generation_status = "failed"
    article.error_message = "A geração foi interrompida antes do fim. Gere de novo."
    article.async_task_id = None


# ─── Endpoints ───────────────────────────────────────────────────

@router.get("", response_model=List[ArticleResponse])
async def list_articles(uid: str = Depends(get_current_uid)):
    """List all articles for the authenticated user, descending by created_at."""
    async with get_session() as db:
        result = await db.execute(
            select(Article)
            .where(Article.user_id == uid)
            .order_by(Article.created_at.desc())
        )
        articles = result.scalars().all()
        for article in articles:
            await _close_lost_task(article)
        return [a.to_dict() for a in articles]


@router.post("", response_model=ArticleResponse, status_code=status.HTTP_201_CREATED)
async def create_article(article_in: ArticleCreate, uid: str = Depends(get_current_uid)):
    """Create a new article for the authenticated user."""
    async with get_session() as db:
        data = article_in.model_dump(exclude_unset=True, by_alias=True)
        meta_val = data.pop("metadata", None)
        if "metadata_" in data:
            meta_val = data.pop("metadata_")
        # Remove fields that exist in the Pydantic schema but not in the SQLAlchemy model
        data.pop("created_by", None)

        new_article = Article(
            user_id=uid,
            metadata_=meta_val,
            **data
        )
        db.add(new_article)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise api_error(409, "ARTICLE_EXISTS", "Já existe um artigo com esse id.")
        await db.refresh(new_article)
        return new_article.to_dict()


@router.get("/{article_id}", response_model=ArticleResponse)
async def get_article(article_id: str, uid: str = Depends(get_current_uid)):
    """Get a specific article by ID."""
    async with get_session() as db:
        result = await db.execute(select(Article).where(Article.id == article_id, Article.user_id == uid))
        article = result.scalar_one_or_none()
        if not article:
            raise HTTPException(
                status_code=404,
                detail=ErrorResponse(error="Artigo não encontrado", code="ARTICLE_NOT_FOUND").model_dump()
            )
        return article.to_dict()


@router.patch("/{article_id}", response_model=ArticleResponse)
async def update_article(article_id: str, article_in: ArticleUpdate, uid: str = Depends(get_current_uid)):
    """Update a specific article."""
    async with get_session() as db:
        result = await db.execute(select(Article).where(Article.id == article_id, Article.user_id == uid))
        article = result.scalar_one_or_none()
        if not article:
            raise HTTPException(
                status_code=404,
                detail=ErrorResponse(error="Artigo não encontrado", code="ARTICLE_NOT_FOUND").model_dump()
            )

        update_data = article_in.model_dump(exclude_unset=True, by_alias=True)
        if "metadata" in update_data:
            update_data["metadata_"] = update_data.pop("metadata")

        columns = {attr.key: attr.columns[0] for attr in Article.__mapper__.column_attrs}
        for field, value in update_data.items():
            column = columns.get(field)
            # Campo desconhecido, ou nulo onde o banco não aceita, não muda nada.
            if column is None or (value is None and not column.nullable):
                continue
            setattr(article, field, value)

        await db.commit()
        await db.refresh(article)
        return article.to_dict()


@router.delete("/{article_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_article(article_id: str, uid: str = Depends(get_current_uid)):
    """Delete a specific article."""
    async with get_session() as db:
        result = await db.execute(select(Article).where(Article.id == article_id, Article.user_id == uid))
        article = result.scalar_one_or_none()
        if not article:
            raise HTTPException(
                status_code=404,
                detail=ErrorResponse(error="Artigo não encontrado", code="ARTICLE_NOT_FOUND").model_dump()
            )

        await db.delete(article)
        await db.commit()
        return None
