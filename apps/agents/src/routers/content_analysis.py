"""
Content Analysis Router
====================================
Standalone content analysis endpoint (not part of article generation pipeline).
Users can analyze any keyword for citations, sentiment, and trends.

Endpoints:
- POST /api/v1/analysis/analyze  → Run full analysis
- GET  /api/v1/analysis/health  → Diz se o DataForSEO está configurado
"""

import logging
from datetime import datetime, timezone

from typing import Literal

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field, field_validator

from squads.analysis_squad import analysis_squad_run
from auth import get_current_uid
from services.credit_service import billing_on, check_and_deduct_credits
from services.dataforseo_client import is_configured
from core.errors import NotConfigured, api_error
from services.url_validation import BlockedAddress, check_url, validate_shape

logger = logging.getLogger("growads.routers.analysis")

router = APIRouter(prefix="/api/v1/analysis", tags=["Content Analysis"])


# ─── Request/Response Models ─────────────────────────────────

class AnalyzeRequest(BaseModel):
    keyword: str = Field(..., min_length=2, max_length=200, description="Focus keyword to analyze")
    mode: Literal["full", "quick"] = Field(default="full", description="'full' (3 sub-agents) or 'quick' (citations only)")
    url: str | None = Field(default=None, description="Optional: published article URL for on-page analysis")

    @field_validator("url")
    @classmethod
    def validate_analysis_url(cls, v: str | None) -> str | None:
        if v is None:
            return v
        return validate_shape(v)  # o destino (DNS) é conferido na rota


class SentimentData(BaseModel):
    positive_pct: float = 0
    negative_pct: float = 0
    neutral_pct: float = 0
    dominant_emotion: str = "neutral"
    emotions: dict = Field(default_factory=dict)


class TrendData(BaseModel):
    trend_direction: str = "stable"
    trend_percentage: float = 0
    sparkline_data: list[dict] = Field(default_factory=list)


class CitationData(BaseModel):
    citation_count: int = 0
    top_citing_domains: list[dict] = Field(default_factory=list)
    top_citations: list[dict] = Field(default_factory=list)
    avg_content_quality: float = 0


class RevenueScenario(BaseModel):
    ad_revenue: float = 0
    affiliate_revenue: float = 0
    total_revenue: float = 0


class RevenueData(BaseModel):
    effective_cpm_brl: float = 0
    scenarios: dict[str, RevenueScenario] = Field(default_factory=dict)
    multipliers: dict[str, float] = Field(default_factory=dict)


class AnalysisReport(BaseModel):
    keyword: str
    mode: str = "full"
    timestamp: str
    overall_score: float = 0
    citations: CitationData = CitationData()
    sentiment: SentimentData = SentimentData()
    trends: TrendData = TrendData()
    revenue_potential: RevenueData = RevenueData()


class AnalyzeResponse(BaseModel):
    success: bool
    report: AnalysisReport | None = None
    error: str | None = None
    credits_used: int = 0


# ─── Endpoints ───────────────────────────────────────────────

@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_content(request: AnalyzeRequest, uid: str = Depends(get_current_uid)):
    """
    Run full content analysis on a keyword.
    Uses DataForSEO Content Analysis API.
    Costs 2 credits (standalone).
    """
    action = "seo_audit"
    cost = 2
    if request.url:
        try:
            await check_url(request.url)
        except BlockedAddress as exc:
            raise api_error(400, "URL_BLOCKED", str(exc))
    if not is_configured():
        raise NotConfigured(
            "DATAFORSEO_NOT_CONFIGURED",
            "Análise não configurada: defina DATAFORSEO_USERNAME e DATAFORSEO_PASSWORD.",
        )
    try:
        # Deduct credits BEFORE starting analysis
        try:
            await check_and_deduct_credits(uid, action, f"Análise de conteúdo: {request.keyword}")
        except HTTPException as e:
            raise e
        except Exception as e:
            logger.error(f"Credit deduction error for analysis uid={uid}: {e}")
            raise HTTPException(status_code=500, detail="Erro interno ao processar créditos. Tente novamente.")

        logger.info(f"Starting analysis for: {request.keyword} (mode: {request.mode})")

        report = await analysis_squad_run(
            keyword=request.keyword,
            mode=request.mode,
        )

        return AnalyzeResponse(
            success=True,
            report=AnalysisReport(
                keyword=report.get("keyword", request.keyword),
                mode=report.get("mode", request.mode),
                timestamp=report.get("timestamp", datetime.now(timezone.utc).isoformat()),
                overall_score=report.get("overall_score", 0),
                citations=CitationData(**{
                    k: v for k, v in report.get("citations", {}).items()
                    if k in CitationData.model_fields
                }),
                sentiment=SentimentData(**{
                    k: v for k, v in report.get("sentiment", {}).items()
                    if k in SentimentData.model_fields
                }),
                trends=TrendData(**{
                    k: v for k, v in report.get("trends", {}).items()
                    if k in TrendData.model_fields
                }),
                revenue_potential=RevenueData(**{
                    k: v for k, v in report.get("revenue_potential", {}).items()
                    if k in RevenueData.model_fields
                }),
            ),
            credits_used=cost if billing_on() else 0,
        )

    except HTTPException:
        # Re-raise HTTP exceptions (402 insufficient credits, etc.) as-is
        raise
    except Exception as e:
        logger.error("Analysis failed: %s", type(e).__name__)
        # Refund credits — user paid but got no value
        try:
            from services.credit_service import refund_credits
            await refund_credits(uid, action, f"Reembolso: análise não concluída para '{request.keyword}'")
        except Exception as refund_err:
            logger.error(f"Credit refund failed: {refund_err}")
        raise api_error(502, "ANALYSIS_FAILED", "Não foi possível concluir a análise. Tente de novo.")


@router.get("/health")
async def analysis_health():
    """Check if DataForSEO integration is configured."""
    ready = is_configured()
    return {
        "service": "content-analysis",
        "dataforseo_configured": ready,
        "status": "ready" if ready else "not_configured",
    }
