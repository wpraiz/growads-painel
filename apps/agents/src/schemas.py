"""
GrowAds Painel — API Schemas
====================================
Pydantic models for request/response validation at the API boundary.
These ensure the Frontend → Backend contract is typed and enforced.
"""

from datetime import datetime, timezone
from typing import Literal, Any

from pydantic import BaseModel, Field


# ─── Brand Profile ───────────────────────────────────────────

class BrandProfile(BaseModel):
    """Brand identity for content personalization."""
    brand_name: str = Field(
        default="",
        max_length=100,
        description="Brand/company name",
        examples=["Minha Marca"],
    )
    tone_of_voice: str = Field(
        default="profissional e acessível",
        max_length=300,
        description="Writing tone/voice for content",
        examples=["profissional e acessível", "informal e divertido"],
    )
    target_audience: str = Field(
        default="",
        max_length=500,
        description="Target audience description",
        examples=["Donos de pequenos negócios"],
    )
    competitors: list[str] = Field(
        default_factory=list,
        description="Main competitors (brands or domains)",
    )
    guidelines: str = Field(
        default="",
        max_length=2000,
        description="Additional brand guidelines and rules",
    )


# ─── Request Models ──────────────────────────────────────────

class ArticleRequest(BaseModel):
    """Request to generate an article."""
    topic: str = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Article topic or title",
        examples=["Marketing Digital para SaaS em 2026"],
    )
    keyword: str = Field(
        default="",
        max_length=200,
        description="Focus keyword for SEO optimization (if different from topic)",
    )
    article_id: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Artigo que a geração atualiza. Sem ele, usa o rascunho vazio de mesmo título ou cria um.",
    )
    intent: Literal["informational", "transactional", "navigational"] = Field(
        default="informational",
        description="Search intent type",
    )
    niche: str = Field(
        default="geral",
        max_length=100,
        description="Content niche (saas_b2b, ecommerce, etc.)",
    )
    tone: str = Field(
        default="profissional e acessível",
        max_length=200,
        description="Writing tone/voice",
    )
    secondary_keywords: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Secondary/related keywords to target in the article",
    )
    model: str | None = Field(
        default=None,
        max_length=50,
        description="Gemini model to use for generation. If not specified, uses server defaults.",
        examples=["gemini-2.5-flash", "gemini-2.5-pro"],
    )
    max_words: int = Field(
        default=3000,
        ge=200,
        le=10000,
        description="Target word count for the generated article",
    )
    # tenant_id is set server-side from auth uid — never accepted from client
    brand_profile: BrandProfile | None = Field(
        default=None,
        description="Optional brand profile to inject into the writer prompt",
    )


# ─── SSE Event Models ───────────────────────────────────────

class SSEEvent(BaseModel):
    """A single Server-Sent Event for the streaming response."""
    event: str = Field(
        description="Event type: phase_update, progress, error, complete",
    )
    phase: str = Field(
        default="",
        description="Current pipeline phase",
    )
    data: dict[str, Any] = Field(
        default_factory=dict,
        description="Event payload",
    )
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
    )

    def to_sse(self) -> str:
        """Format as SSE wire protocol."""
        import json
        payload = json.dumps(self.model_dump(), ensure_ascii=False)
        return f"event: {self.event}\ndata: {payload}\n\n"


# ─── WordPress Integration ──────────────────────────────────

class WPConnectionRequest(BaseModel):
    """Credenciais para testar a conexão com o WordPress (não são guardadas)."""
    wp_url: str = Field(..., max_length=500, examples=["https://seusite.com.br"])
    wp_user: str = Field(..., max_length=150)
    wp_app_password: str = Field(..., max_length=200)


class SimplePublishRequest(BaseModel):
    """Simplified publish request — credentials fetched from DB."""
    title: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Article title",
    )
    content: str = Field(
        ...,
        min_length=1,
        max_length=500_000,
        description="HTML content of the article",
    )
    slug: str = Field(
        default="",
        max_length=200,
        description="URL slug for the post (optional)",
    )
    status: Literal["draft", "publish", "future"] = Field(
        default="draft",
        description="Post status: 'draft', 'publish', or 'future' (scheduled)",
    )
    seo_title: str = Field(default="", max_length=200, description="Título para buscadores (opcional)")
    seo_desc: str = Field(default="", max_length=500, description="Meta descrição (opcional)")
    wp_post_id: int | None = Field(default=None, ge=1, description="Post já criado, para atualizar")
    wp_site: str = Field(default="", max_length=500, description="Site onde o `wp_post_id` foi criado")
    wp_status: str = Field(
        default="",
        max_length=20,
        description="Como o post ficou no último envio do painel: `publish` = o painel entende que está no ar",
    )
    article_id: str = Field(
        default="",
        max_length=100,
        description="Artigo do painel de onde o envio sai. Com ele, a API confere o post que o artigo já tem "
        "e deixa passar um envio de cada vez",
    )
    image_url: str = Field(default="", max_length=1000, description="Capa que o editor mostra, guardada por esta API")
    wp_image_url: str | None = Field(
        default=None,
        max_length=1000,
        description="Capa que o painel já mandou a este post: vazio = nenhuma; ausente = não se sabe",
    )
    scheduled_date: str | None = Field(
        default=None,
        description="ISO 8601 date for scheduled posts (required when status='future'). E.g. '2026-03-15T10:00:00'",
    )
    # tenant_id is set server-side from auth uid — never accepted from client
    generate_image: bool = Field(
        default=True,
        description="Auto-generate featured image via Gemini",
    )


class GenerateImageRequest(BaseModel):
    """Request to generate an independent featured image."""
    title: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Article title or topic to use as image context",
    )


class GenerateImageResponse(BaseModel):
    """Response after generating and uploading an image."""
    image_url: str = Field(description="URL da imagem guardada")
    message: str = Field(default="Imagem gerada com sucesso", description="Status message")


class PublishResponse(BaseModel):
    """Response after publishing to WordPress."""
    post_id: int = Field(description="WordPress post ID")
    edit_link: str = Field(description="Link to edit the post in WP admin")
    status: str = Field(default="draft", description="Post status")
    link: str = Field(default="", description="Public post permalink")
    image_url: str = Field(default="", description="Featured image URL")
    wp_image_url: str = Field(
        default="",
        description="Capa que este envio pôs no post; vazio se nenhuma. Quando o envio atualiza o post que o artigo "
        "já tinha e o pedido não sabia dele, é a capa que o post já recebeu do painel",
    )
    via: str = Field(default="", description="plugin, plugin_legacy ou wordpress_rest")
    updated: bool = Field(default=False, description="O envio atualizou um post que já existia, em vez de criar um")
    site_url: str = Field(default="", description="Site onde o post está")
    warnings: list[str] = Field(default_factory=list)


class SEOReviewResponse(BaseModel):
    """Deep quality audit from the SEO Critic agent."""
    score: float = 0.0
    fidelity: float = 0.0
    seo_adherence: float = 0.0
    tone_match: float = 0.0
    readability: float = 0.0
    originality: float = 0.0
    quality: float = 0.0
    feedback: str = ""
    approved: bool = False


# ─── Brand Knowledge Schemas ─────────────────────────────────

class BrandKnowledgeIngestRequest(BaseModel):
    """Request to ingest brand knowledge."""
    content: str = Field(
        ...,
        min_length=10,
        description="Text content to ingest",
        examples=["Nossa marca foca em PMEs...", "Nossos principais produtos são..."]
    )
    source_url: str | None = Field(
        default=None,
        description="Optional origin URL of the content"
    )
    metadata_json: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional additional metadata"
    )


class BrandKnowledgeIngestResponse(BaseModel):
    """Response after ingesting brand knowledge."""
    id: str = Field(description="Database ID of the new knowledge entry")
    status: str = Field(default="success")
    tokens: int = Field(default=0, description="Tokens used for embedding")


class BrandKnowledgeMatch(BaseModel):
    """A matched knowledge segment."""
    id: str
    content: str
    source_url: str | None
    similarity: float = Field(description="Cosine similarity distance (0 to 1)")


class BrandKnowledgeQueryResponse(BaseModel):
    """Response containing relevant brand knowledge."""
    query: str
    results: list[BrandKnowledgeMatch]


# ─── Response Models ─────────────────────────────────────────

class HealthResponse(BaseModel):
    """Health check response."""
    status: Literal["healthy", "degraded", "unhealthy"] = "healthy"
    version: str = ""
    model: str = ""
    llm_provider: str = ""
    llm_configured: bool = False
    uptime_seconds: float = 0.0


class ArticleResponse(BaseModel):
    """Final article response (for non-streaming mode)."""
    article_id: str = ""
    title: str = ""
    topic: str = ""
    word_count: int = 0
    seo_score: float = 0.0
    seo_review: SEOReviewResponse | None = None
    draft_markdown: str = ""
    generation_time_seconds: float = 0.0
    model_used: str = ""
    tokens_used: int = 0
    approved: bool = False


class ErrorResponse(BaseModel):
    """Standard error response."""
    error: str
    detail: str = ""
    code: str = "INTERNAL_ERROR"
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
    )
