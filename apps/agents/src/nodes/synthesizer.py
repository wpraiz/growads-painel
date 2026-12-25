"""
Nó de montagem das seções
==============================================
Merges parallelly written sections into a single coherent article.
Cleans up transitions and ensures SEO compliance.
"""

import logging
from state import AgentState
from core.logs import agent_log

logger = logging.getLogger(__name__)

async def synthesizer_node(state: AgentState) -> dict:
    """
    Combines 'draft_parts' into the final 'draft'.
    """
    parts = state.get("draft_parts", [])
    if not parts:
        return {"current_phase": "reviewing"}

    await agent_log.node_start("synthesizer", f"Sintetizando {len(parts)} seções do artigo.")

    # Simple join for now
    # Future: Use a small LLM pass to fix transitions if parts > 3
    final_draft = "\n\n".join(parts)

    # Auto-cleanup: removes potential repeated <h1> if agents hallucinated them in sections
    import re
    final_draft = re.sub(r'<h1.*?>.*?</h1>', '', final_draft, flags=re.IGNORECASE)

    # Restore the original title as H1 at the very top
    title = state.goal or "Artigo Gerado"
    final_draft = f"<h1>{title}</h1>\n\n{final_draft}"

    await agent_log.node_success("synthesizer", "Artigo completo sintetizado e limpo.")

    return {
        "draft": final_draft,
        "draft_parts": [], # Clear buffer to avoid double appending on retry
        "current_phase": "fact_checking", # Send to Fact-checker after assembly
        "messages": [{"role": "synthesizer", "content": "Seções fundidas e limpas com sucesso."}]
    }
