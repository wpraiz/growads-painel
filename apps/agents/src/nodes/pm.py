"""
Evolution Agent (PM) Node

The PM (Project Manager / Evolution Agent) maintains CLEAN CONTEXT.
It NEVER sees raw article text, research data, or technical logs.
It ONLY stores and retrieves metadata and strategic decisions.

This prevents Context Drift — the #1 enemy of long-running agent systems.

Persistence: PostgreSQL `project_events` table (V01 FIX).
Niche detection: config/niches.json (V02 FIX).
"""

import json
import logging
from pathlib import Path

from sqlalchemy import select

from state import AgentState, ArticleMetadata
from db import get_session
from models import ProjectEvent
from core.logs import agent_log

log = logging.getLogger(__name__)


# ─── V02 FIX: Niche map carregado de config/niches.json ─────────

_NICHES_CONFIG_PATH = Path(__file__).parent.parent / "config" / "niches.json"
_niche_config: dict | None = None


def _load_niche_config() -> dict:
    """Carrega config de nichos do JSON. Cache em memória após primeiro load."""
    global _niche_config
    if _niche_config is not None:
        return _niche_config

    try:
        with open(_NICHES_CONFIG_PATH, "r", encoding="utf-8") as f:
            _niche_config = json.load(f)
        log.info(f"Niche config loaded: {len(_niche_config.get('mappings', {}))} mappings")
    except FileNotFoundError:
        log.warning(f"niches.json não encontrado em {_NICHES_CONFIG_PATH} — usando fallback")
        _niche_config = {
            "mappings": {
                "saas": "saas_b2b", "b2b": "saas_b2b",
                "financ": "financas_transacional", "invest": "financas_transacional",
                "marketing": "marketing_digital", "seo": "marketing_digital",
            },
            "default_niche": "marketing_digital",
        }
    except json.JSONDecodeError as e:
        log.error(f"Erro ao parsear niches.json: {e} — usando fallback")
        _niche_config = {"mappings": {}, "default_niche": "marketing_digital"}

    return _niche_config


def detect_niche(goal: str) -> str:
    """Detecta nicho a partir do goal usando config/niches.json."""
    config = _load_niche_config()
    mappings = config.get("mappings", {})
    default = config.get("default_niche", "marketing_digital")

    goal_lower = goal.lower()
    for keyword, niche in mappings.items():
        if keyword in goal_lower:
            return niche
    return default


# ─── V01 FIX: Persistência via PostgreSQL ────────────────────────

PM_SYSTEM_PROMPT = """Você é o Agente de Evolução (PM) do GrowAds Painel.

Seu papel é ser a MEMÓRIA ESTRATÉGICA do projeto. Você:
1. Mantém registro do que já foi publicado (só metadados — NUNCA texto)
2. Lembra do tom de voz aprovado por marca/tenant
3. Rastreia keywords já atacadas (para evitar canibalização)
4. Informa o Supervisor sobre diretrizes e histórico

REGRAS:
- NUNCA gere conteúdo
- NUNCA veja texto bruto de artigos
- NUNCA acesse APIs externas
- Responda APENAS com metadados e diretrizes
- Seja conciso — o Supervisor precisa de resumos, não relatórios
"""


async def _get_project_history(tenant_id: str) -> list[dict]:
    """
    Retrieve project history for a tenant from PostgreSQL.
    Fallback gracioso se DB estiver indisponível.
    """
    try:
        async with get_session() as session:
            result = await session.execute(
                select(ProjectEvent)
                .where(ProjectEvent.tenant_id == tenant_id)
                .order_by(ProjectEvent.created_at.asc())
                .limit(200)  # Limita para não explodir contexto
            )
            events = result.scalars().all()
            return [e.to_dict() for e in events]
    except Exception as e:
        log.debug(f"DB indisponível para PM history (tenant={tenant_id}): {e}")
        return []


async def _record_event(tenant_id: str, event_type: str, metadata: dict, decided_by: str = "supervisor"):
    """
    Record a project event to PostgreSQL.
    Fallback silencioso se DB estiver indisponível (não bloqueia pipeline).
    """
    try:
        async with get_session() as session:
            event = ProjectEvent(
                tenant_id=tenant_id,
                event_type=event_type,
                metadata_json=metadata,
                decided_by=decided_by,
            )
            session.add(event)
        log.debug(f"PM event recorded: {event_type} for {tenant_id}")
    except Exception as e:
        log.debug(f"PM event não gravado (tenant={tenant_id}, type={event_type}): {e}")


# ─── Main PM Node ────────────────────────────────────────────────

async def evolution_agent_node(state: AgentState) -> dict:
    """
    PM Node — provides clean context to the Supervisor.

    Input: Supervisor's question (implicit in state)
    Output: pm_context with project history summary + active directives
    """
    tenant_id = state["tenant_id"]
    goal = state.get("goal", "")

    await agent_log.node_start("pm", f"Carregando contexto do tenant: {tenant_id}")

    # Retrieve history from PostgreSQL (V01 FIX)
    history = await _get_project_history(tenant_id)

    # Build clean context summary
    published_count = sum(1 for h in history if h.get("event_type") == "article_published")
    keywords_used = [
        str(h["metadata"]["keyword"])
        for h in history
        if h.get("event_type") == "article_published" and (h.get("metadata") or {}).get("keyword")
    ]
    active_directives = [
        h["metadata"].get("directive")
        for h in history
        if h.get("event_type") == "directive_set" and h.get("metadata")
    ]

    # Get tone preferences
    tone_events = [h for h in history if h.get("event_type") == "tone_approved"]
    current_tone = (
        tone_events[-1]["metadata"].get("tone")
        if tone_events and tone_events[-1].get("metadata")
        else "profissional e acessível"
    )

    # Detect niche from goal keywords (V02 FIX — config-based)
    niche = detect_niche(goal)

    pm_context = {
        "total_published": published_count,
        "keywords_used": list(set(keywords_used)),
        "active_directives": [d for d in active_directives if d],
        "current_tone": current_tone,
        "niche": niche,
        "last_activity": history[-1]["created_at"] if history else None,
        "summary": f"{published_count} artigos publicados. Tom atual: {current_tone}. Nicho: {niche}.",
    }

    await agent_log.node_success("pm", f"Contexto: {niche}, {published_count} artigos, tom: {current_tone}")

    return {
        "pm_context": pm_context,
        "pm_history": [],  # Populado se necessário por outros nós
        "messages": [{
            "role": "pm",
            "content": f"Contexto do projeto: {pm_context['summary']} Keywords já usadas: {', '.join(keywords_used[:10]) or 'nenhuma ainda'}."
        }],
    }


# ─── Helper Functions (chamadas por outros nós) ─────────────────

async def record_publication(tenant_id: str, article_meta: ArticleMetadata):
    """Helper to record a publication event (called by Publisher after success)."""
    await _record_event(
        tenant_id=tenant_id,
        event_type="article_published",
        metadata={
            "title": article_meta.title,
            "keyword": article_meta.keyword,
            "niche": article_meta.niche,
            "seo_score": article_meta.seo_score,
            "tone": article_meta.tone,
        },
        decided_by="publisher",
    )


async def record_directive(tenant_id: str, directive: str, decided_by: str = "human"):
    """Helper to record a human directive (called by Supervisor after approval)."""
    await _record_event(
        tenant_id=tenant_id,
        event_type="directive_set",
        metadata={"directive": directive},
        decided_by=decided_by,
    )
