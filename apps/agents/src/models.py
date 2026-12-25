"""
Tabelas do GrowAds Painel. Funcionam em SQLite (padrão) e PostgreSQL:
os tipos próprios do PostgreSQL entram como variante, com JSON no SQLite.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    JSON,
    String,
    Text,
    ForeignKey,
    UniqueConstraint,
    Uuid, Index, text,
)
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from pgvector.sqlalchemy import Vector


# ─── Tipos que mudam com o banco ─────────────────────────────────

JSONType = JSON().with_variant(JSONB(), "postgresql")
TextList = JSON().with_variant(ARRAY(Text), "postgresql")
# Vector por fora para manter `cosine_distance` no PostgreSQL.
EmbeddingType = Vector(768).with_variant(JSON(), "sqlite")


# ─── Base ────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    """Base class for all models."""
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


# ─── Workspaces ──────────────────────────────────────────────────

class Workspace(Base):
    """User workspaces, separating projects, domains, and niches. Replaces Supabase 'workspaces' table."""

    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[str] = mapped_column(
        String(200), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(Text, nullable=True, default="")
    logo_url: Mapped[str] = mapped_column(Text, nullable=True)

    niche: Mapped[str] = mapped_column(Text, nullable=True, default="")
    audience: Mapped[str] = mapped_column(Text, nullable=True, default="")
    tone: Mapped[list] = mapped_column(TextList, default=lambda: ["Profissional"])
    competitors: Mapped[list] = mapped_column(TextList, default=list)

    wp_url: Mapped[str] = mapped_column(String(500), nullable=True)
    wp_user: Mapped[str] = mapped_column(String(200), nullable=True)
    wp_app_password: Mapped[str] = mapped_column(Text, nullable=True)  # cifrada

    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "owner_id": self.owner_id,
            "name": self.name,
            "domain": self.domain,
            "logo_url": self.logo_url,
            "niche": self.niche,
            "audience": self.audience,
            "tone": list(self.tone) if self.tone else [],
            "competitors": list(self.competitors) if self.competitors else [],
            "wp_url": self.wp_url,
            "wp_user": self.wp_user,
            "wp_app_password": "••••••••" if self.wp_app_password else None,
            "is_default": self.is_default,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── Brand Profile ───────────────────────────────────────────────

class BrandProfile(Base):
    """Brand identity for content personalization. One per tenant."""

    __tablename__ = "brand_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, default="default"
    )
    brand_name: Mapped[str] = mapped_column(String(100), default="")
    tone_of_voice: Mapped[str] = mapped_column(
        String(300), default="profissional e acessível"
    )
    target_audience: Mapped[str] = mapped_column(String(500), default="")
    competitors: Mapped[dict] = mapped_column(JSON, default=list)
    guidelines: Mapped[str] = mapped_column(Text, default="")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "brand_name": self.brand_name,
            "tone_of_voice": self.tone_of_voice,
            "target_audience": self.target_audience,
            "competitors": self.competitors or [],
            "guidelines": self.guidelines,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── WordPress Credentials ──────────────────────────────────────

class WPCredentials(Base):
    """WordPress API credentials. Password encrypted via Fernet AES."""

    __tablename__ = "wp_credentials"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, default="default"
    )
    wp_url: Mapped[str] = mapped_column(String(500), default="")
    wp_user: Mapped[str] = mapped_column(String(200), default="")
    wp_app_password_encrypted: Mapped[str] = mapped_column(Text, default="")
    is_connected: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self, mask_password: bool = True) -> dict:
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "wp_url": self.wp_url,
            "wp_user": self.wp_user,
            "wp_app_password": "••••••••" if mask_password else None,
            "is_configured": bool(self.wp_app_password_encrypted),
            "is_connected": self.is_connected,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── Articles ────────────────────────────────────────────────────

class Article(Base):
    """Generated articles and their metadata. Replaces Supabase 'articles' table."""

    __tablename__ = "articles"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(200), nullable=True, index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(Text, default="")
    keyword: Mapped[str] = mapped_column(Text, nullable=True, default="")
    generation_status: Mapped[str] = mapped_column(Text, nullable=True, default="idle")
    generation_type: Mapped[str] = mapped_column(Text, nullable=True, default="one_shot")
    editorial_status: Mapped[str] = mapped_column(Text, nullable=True, default="draft")
    folder: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True, default=_utcnow, onupdate=_utcnow)
    html_content: Mapped[str] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONType, nullable=True)
    seo_review: Mapped[dict] = mapped_column(JSONType, nullable=True)
    current_phase: Mapped[str] = mapped_column(Text, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=True)
    image_url: Mapped[str] = mapped_column(Text, nullable=True)
    wp_post_id: Mapped[int] = mapped_column(Integer, nullable=True)
    wp_link: Mapped[str] = mapped_column(Text, nullable=True)
    async_task_id: Mapped[str] = mapped_column(Text, nullable=True)
    research_data: Mapped[dict] = mapped_column(JSONType, nullable=True)
    keyword_brief: Mapped[dict] = mapped_column(JSONType, nullable=True)
    article_outline: Mapped[dict] = mapped_column(JSONType, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "workspace_id": str(self.workspace_id) if self.workspace_id else None,
            "title": self.title,
            "keyword": self.keyword,
            "generation_status": self.generation_status,
            "generation_type": self.generation_type,
            "editorial_status": self.editorial_status,
            "folder": self.folder,
            "created_by": str(self.user_id) if self.user_id else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "html_content": self.html_content,
            "metadata": self.metadata_,
            "seo_review": self.seo_review,
            "current_phase": self.current_phase,
            "error_message": self.error_message,
            "image_url": self.image_url,
            "wp_post_id": self.wp_post_id,
            "wp_link": self.wp_link,
            "async_task_id": self.async_task_id,
            "research_data": self.research_data,
            "keyword_brief": self.keyword_brief,
            "article_outline": self.article_outline,
        }

# ─── Golden Benchmarks ──────────────────────────────────────────

class GoldenBenchmark(Base):
    """Niche-specific content benchmarks from the Golden Dataset.
    Used by the Critic Agent to enforce Hard Rules."""

    __tablename__ = "golden_benchmarks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    niche_name: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False
    )
    target_word_count_min: Mapped[int] = mapped_column(Integer, default=500)
    target_word_count_max: Mapped[int] = mapped_column(Integer, default=3000)
    target_h2_min: Mapped[int] = mapped_column(Integer, default=3)
    target_h2_max: Mapped[int] = mapped_column(Integer, default=8)
    avg_word_count: Mapped[float] = mapped_column(Float, default=0.0)
    median_word_count: Mapped[float] = mapped_column(Float, default=0.0)
    avg_h2: Mapped[float] = mapped_column(Float, default=0.0)
    avg_h3: Mapped[float] = mapped_column(Float, default=0.0)
    structure_style: Mapped[str] = mapped_column(String(20), default="flat")
    top_domains: Mapped[dict] = mapped_column(JSON, default=list)
    raw_stats: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "niche_name": self.niche_name,
            "target_word_count_min": self.target_word_count_min,
            "target_word_count_max": self.target_word_count_max,
            "target_h2_min": self.target_h2_min,
            "target_h2_max": self.target_h2_max,
            "avg_word_count": self.avg_word_count,
            "median_word_count": self.median_word_count,
            "avg_h2": self.avg_h2,
            "avg_h3": self.avg_h3,
            "structure_style": self.structure_style,
            "top_domains": self.top_domains or [],
        }


# ─── Reference Articles ─────────────────────────────────────────

class ReferenceArticle(Base):
    """Individual articles from the Golden Dataset.
    Future: add vector(768) column for pgvector RAG."""

    __tablename__ = "reference_articles"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    niche_name: Mapped[str] = mapped_column(
        String(50), ForeignKey("golden_benchmarks.niche_name"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    domain: Mapped[str] = mapped_column(String(200), default="")
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    h2_count: Mapped[int] = mapped_column(Integer, default=0)
    h3_count: Mapped[int] = mapped_column(Integer, default=0)
    content_html: Mapped[str] = mapped_column(Text, default="")
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingType, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONType, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "niche_name": self.niche_name,
            "title": self.title,
            "url": self.url,
            "domain": self.domain,
            "word_count": self.word_count,
            "h2_count": self.h2_count,
            "h3_count": self.h3_count,
        }


# ─── User Credits ───────────────────────────────────────────────

class UserCredits(Base):
    """Credit balance per Firebase user."""

    __tablename__ = "user_credits"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    firebase_uid: Mapped[str] = mapped_column(
        String(200), unique=True, nullable=False
    )
    balance: Mapped[int] = mapped_column(Integer, default=100)  # Free starter credits
    plan: Mapped[str] = mapped_column(String(50), default="starter")  # starter, pro, agency
    mp_customer_id: Mapped[str] = mapped_column(String(200), default="")  # MercadoPago customer ID

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "firebase_uid": self.firebase_uid,
            "balance": self.balance,
            "plan": self.plan,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── Credit Transactions ────────────────────────────────────────

class CreditTransaction(Base):
    """Ledger of credit operations: purchases, deductions, refunds."""

    __tablename__ = "credit_transactions"
    # Um pagamento credita uma vez só. Movimentos sem pagamento ficam de fora.
    __table_args__ = (
        Index(
            "uq_credit_tx_mp_payment", "mp_payment_id", unique=True,
            sqlite_where=text("mp_payment_id <> ''"), postgresql_where=text("mp_payment_id <> ''"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )     # UUID v4 primary key
    firebase_uid: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)  # + for credit, - for debit
    tx_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # purchase, deduction, refund, bonus
    description: Mapped[str] = mapped_column(String(500), default="")
    mp_payment_id: Mapped[str] = mapped_column(String(200), default="")  # MercadoPago ref
    balance_after: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "amount": self.amount,
            "tx_type": self.tx_type,
            "description": self.description,
            "balance_after": self.balance_after,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── Project Events (PM / Evolution Agent) ─────────────────────

class ProjectEvent(Base):
    """Strategic project events tracked by the PM (Evolution Agent).
    Used for project memory: publications, directives, tone approvals."""

    __tablename__ = "project_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True, default="default"
    )
    event_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # article_published, directive_set, tone_approved
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    decided_by: Mapped[str] = mapped_column(String(100), default="supervisor")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "event_type": self.event_type,
            "metadata": self.metadata_json or {},
            "decided_by": self.decided_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── Audit Logs (Enterprise Governance) ────────────────────────
class AuditLog(Base):
    """
    Detailed trail of AI operations and credit usage.
    Used for Enterprise monitoring and billing transparency.
    """

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True, default="default"
    )
    firebase_uid: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    operation_type: Mapped[str] = mapped_column(String(50), nullable=False) # article_generate, fact_check, etc.
    agent_id: Mapped[str] = mapped_column(String(100), default="system")
    status: Mapped[str] = mapped_column(String(20), default="success") # success, error, retry
    credits_deducted: Mapped[int] = mapped_column(Integer, default=0)
    tokens_consumed: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "firebase_uid": self.firebase_uid,
            "operation": self.operation_type,
            "agent": self.agent_id,
            "status": self.status,
            "cost": self.credits_deducted,
            "tokens": self.tokens_consumed,
            "duration": self.duration_ms,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── Brand Knowledge (BOLA) ──────────────────────────────────────

class BrandKnowledge(Base):
    """
    Brand Knowledge database (BOLA).
    Stores text chunks and their embeddings for semantic retrieval via RAG.
    """

    __tablename__ = "brand_knowledge"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True, default="default"
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingType, nullable=True)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONType, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "content": self.content,
            "source_url": self.source_url,
            "metadata": self.metadata_json or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }



# ─── Autenticação local ─────────────────────────────────────────

class LocalUser(Base):
    """Conta dona do modo local. `owner_slot` único garante que só existe uma."""

    __tablename__ = "local_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_slot: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LocalSession(Base):
    """Sessão aberta. Sair apaga a linha e o token deixa de valer."""

    __tablename__ = "local_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("local_users.id"), nullable=False, index=True)
    expires_at: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ─── Diagnóstico ────────────────────────────────────────────────

class DiagnosticRun(Base):
    """Última rodada de diagnóstico de cada site. `started_at` segura o intervalo entre rodadas."""

    __tablename__ = "diagnostic_runs"
    __table_args__ = (UniqueConstraint("owner_id", "site_url", name="uq_diagnostic_owner_site"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    site_url: Mapped[str] = mapped_column(String(500), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    started_at: Mapped[int] = mapped_column(Integer, nullable=False)
    result: Mapped[dict] = mapped_column(JSONType, nullable=True)
