"""
GrowAds Painel — Onboarding Router
==========================================
Primeiros passos: análise do site, sugestão de temas e conferência do WordPress.
"""

import json
import logging
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from auth import get_current_uid
from core.errors import api_error
from services import llm
from services.credit_service import check_and_deduct_credits, refund_credits
from services.analytics import posthog_client
from services.url_validation import BlockedAddress, check_url, safe_client, validate_shape
from services.wordpress import PLUGIN_URL, WordPressClient, WordPressError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])

# ─── Pydantic Request Models ─────────────────────────────────────

class AnalyzeSiteRequest(BaseModel):
    url: str

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("URL is required")
        return validate_shape(v)


class GenerateTopicsRequest(BaseModel):
    brand_name: str = Field(default="", max_length=200)
    niche: str = Field(default="", max_length=200)
    content_pillars: list[str] = Field(default_factory=list, max_length=20)
    target_audience: list[str] = Field(default_factory=list, max_length=20)


class ValidateWPRequest(BaseModel):
    wp_url: str
    wp_user: str | None = None
    wp_password: str | None = None

    @field_validator("wp_url")
    @classmethod
    def validate_wp_url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v:
            raise ValueError("URL is required")
        return validate_shape(v)

async def _check_destination(url: str) -> None:
    try:
        await check_url(url)
    except BlockedAddress as exc:
        raise api_error(400, "URL_BLOCKED", str(exc))


# system_instruction estática — regras de formato que não mudam entre requests
ONBOARDING_SYSTEM_INSTRUCTION = """Você é o assistente de onboarding do GrowAds Painel.
Suas responsabilidades:
1. Analisar sites e gerar perfis de marca precisos e detalhados.
2. Gerar sugestões de tópicos de artigos otimizados para SEO.

Regras de output:
- Responda SEMPRE em JSON válido, sem markdown, sem explicação.
- Todos os textos devem ser em Português do Brasil.
- Seja específico e prático nas sugestões — evite generalizações.
- Adapte-se ao nicho e público-alvo do site analisado."""


async def _generate_json(prompt: str, purpose: str, topic: str):
    text, _usage = await llm.generate_text(
        prompt,
        system=ONBOARDING_SYSTEM_INSTRUCTION,
        model=llm.resolve_model("onboarding"),
        temperature=0.4,
        max_output_tokens=4096,
        thinking_budget=2048,
        purpose=purpose,
        context={"topic": topic},
    )
    return json.loads(llm.strip_code_fence(text))


@router.post("/analyze-site")
async def analyze_site(body: AnalyzeSiteRequest, uid: str = Depends(get_current_uid)):
    """
    Scrape a site URL and return AI-generated brand profile data.
    If scraping fails, uses the URL domain to generate reasonable defaults.
    Costs 2 credits (seo_audit equivalent — site analysis).
    """
    url = body.url
    await _check_destination(url)
    llm.ensure_configured()

    await check_and_deduct_credits(uid, "seo_audit")

    # Lê o começo da página para pegar o título
    site_title = ""
    try:
        async with safe_client(timeout=10, follow_redirects=True) as http:
            resp = await http.get(url)
            html = resp.text[:5000]  # First 5KB
            if "<title>" in html.lower():
                start = html.lower().index("<title>") + 7
                end = html.lower().index("</title>", start)
                site_title = html[start:end].strip()[:200]
    except Exception as e:
        log.warning("Página não lida: %s", type(e).__name__)

    try:
        prompt = f"""Analyze this website and generate a comprehensive brand profile in JSON format.
Website URL: {url}
Website title: {site_title or 'Unknown'}

Return a JSON object with these fields:
- brand_name: string (brand name)
- niche: string (main niche/industry in Portuguese)
- about_brand: string (brief description in Portuguese, 2-3 sentences)
- target_audience: array of strings (5 target audience segments in Portuguese)
- brand_voice: array of strings (4 voice attributes in Portuguese)
- competitors: array of strings (6-8 competitors)
- content_pillars: array of strings (6-8 content pillar topics in Portuguese)
- tone: string (tone description in Portuguese)

Be specific to this brand. Return ONLY valid JSON, no markdown."""

        data = await _generate_json(prompt, "brand_profile", url)
        posthog_client.capture(
            distinct_id=uid,
            event="onboarding_site_analyzed",
            properties={"success": True},
        )
        return {"success": True, "data": data}

    except Exception as e:
        log.error("Análise de site não concluída: %s", type(e).__name__)
        await refund_credits(uid, "seo_audit", "Análise de site não concluída")
        raise api_error(502, "ANALYSIS_FAILED", "Não foi possível analisar o site. Tente de novo.")


@router.post("/generate-topics")
async def generate_topics(body: GenerateTopicsRequest, uid: str = Depends(get_current_uid)):
    """
    Generate 3 article topic suggestions based on brand profile.
    Costs 2 credits (keyword_research equivalent — topic ideation).
    """
    llm.ensure_configured()
    await check_and_deduct_credits(uid, "keyword_research")

    brand_name = body.brand_name
    niche = body.niche
    pillars = body.content_pillars
    audience = body.target_audience

    try:
        prompt = f"""Generate 3 high-value article topic suggestions for this brand.

Brand: {brand_name}
Niche: {niche}
Content Pillars: {', '.join(pillars[:5])}
Target Audience: {', '.join(audience[:3])}

Return a JSON array with 3 objects, each having:
- title: string (article title in Portuguese, compelling and SEO-optimized. DO NOT include the current year like "2024" or "2025")
- pillar: string (which content pillar this belongs to)
- difficulty: string (one of: "FÁCIL", "MÉDIO", "ALTO VALOR")
- description: string (brief description of the article in Portuguese)

Return ONLY valid JSON array, no markdown."""

        topics = await _generate_json(prompt, "topics", niche or brand_name)
        posthog_client.capture(
            distinct_id=uid,
            event="onboarding_topics_generated",
            properties={"topic_count": len(topics) if isinstance(topics, list) else 0},
        )
        return {"success": True, "topics": topics}

    except Exception as e:
        log.error("Temas não gerados: %s", type(e).__name__)
        await refund_credits(uid, "keyword_research", "Temas não gerados")
        raise api_error(502, "TOPICS_FAILED", "Não foi possível gerar os temas. Tente de novo.")


@router.post("/validate-wp")
async def validate_wp(body: ValidateWPRequest, uid: str = Depends(get_current_uid)):
    """
    Confere se o endereço é um WordPress, se as credenciais valem e se o plugin
    WPRaiz Content API Tool está ativo. Não usa créditos.
    """
    await _check_destination(body.wp_url)
    client = WordPressClient(body.wp_url, body.wp_user or "", body.wp_password or "")
    try:
        info = await client.inspect()
    except WordPressError as e:
        return {
            "valid": False,
            "is_wordpress": False,
            "has_plugin": False,
            "has_categories_endpoint": False,
            "auth_valid": False,
            "plugin_url": PLUGIN_URL,
            "error": str(e),
        }
    plugin = info["plugin"]
    return {
        "valid": True,
        "is_wordpress": info["is_wordpress"],
        "has_plugin": plugin["active"],
        "plugin_version": plugin["version"],
        "recommend_plugin": info["is_wordpress"] and not plugin["active"],
        "plugin_url": PLUGIN_URL,
        "has_categories_endpoint": info["has_categories_endpoint"],
        "auth_valid": info["auth_valid"],
        "wp_url": body.wp_url,
    }
