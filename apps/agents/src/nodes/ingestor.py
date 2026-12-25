"""
Nó de ingestão de conhecimento
===================================================
Automatically embeds and stores high-quality generated articles
into the reference_articles table for future RAG cycles.
"""

import logging
import time
from typing import Any
from db import get_session
from models import ReferenceArticle
from state import AgentState
from core.logs import agent_log
from services import llm

logger = logging.getLogger(__name__)

async def ingestor_node(state: AgentState) -> dict[str, Any]:
    """
    Ingests the final draft into the Golden Dataset if it meets quality bars.
    """
    draft = state.get("draft") or ""
    niche = state.get("niche") or "tecnologia"
    goal = state.get("goal") or "Untitled Article"
    seo_review = state.get("seo_review") or {}

    # Only ingest if quality is high (>85 score)
    score = seo_review.get("score", 0)
    if score < 8.5:
        logger.info(f"Ingestor: Article score {score} too low for ingestion. Skipping.")
        return {"current_phase": "done"}

    await agent_log.node_start("ingestor", f"Ingerindo artigo de alta qualidade: {goal}")

    embedding = None
    if llm.is_configured():
        try:
            embedding = await llm.embed(draft[:5000])
        except Exception as e:
            logger.error("Ingestor: embedding não gerado (%s)", type(e).__name__)

    async with get_session() as session:
        try:
            # Create new reference article entry
            new_ref = ReferenceArticle(
                niche_name=niche,
                title=goal,
                url=state.get("published_url") or "",
                domain="interno",
                word_count=len(draft.split()),
                content_html=draft,
                embedding=embedding,
                metadata_json={
                    "source": "ai_generated",
                    "seo_score": score,
                    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                }
            )
            session.add(new_ref)
            await session.commit()

            await agent_log.node_success("ingestor", f"Conhecimento expandido com sucesso: {goal}")

        except Exception as e:
            logger.error(f"Ingestor: DB save failed: {e}")
            await session.rollback()

    return {
        "current_phase": "done",
        "messages": [{"role": "system", "content": f"Conhecimento proprietário expandido com o artigo '{goal}'."}]
    }
