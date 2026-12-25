"""
Nó de expansão de seções
=========================================
Expands specific sections of an article using recursive depth.
Gathers more details for thin sections to hit word count targets.
"""

import logging

from state import AgentState
from services import llm
from services.html_sanitizer import sanitize_html

logger = logging.getLogger(__name__)


async def expander_node(state: AgentState) -> dict:
    """
    Takes 'recursive_sections' from state and expands them.
    Merges back into the 'draft'.
    """
    sections_to_expand = state.get("recursive_sections", [])
    if not sections_to_expand:
        return {"current_phase": "reviewing"}

    model_to_use = llm.resolve_model("expander")

    expanded_draft = state.draft or ""

    for section in sections_to_expand:
        heading = section.get("heading")
        context = section.get("context", "")

        prompt = f"""
        Você é um Especialista em Conteúdo Profundo. Sua tarefa é expandir a seção abaixo de um artigo SEO.

        Título da Seção: {heading}
        Contexto Atual: {context}

        OBJETIVO: Adicione 300-500 palavras de conteúdo claro, com exemplos práticos.
        Não invente número, estudo nem citação. Mantenha o tom profissional.

        SAÍDA: Apenas o HTML da seção expandida (sem <html>/<body>).
        """

        try:
            new_content, _usage = await llm.generate_text(
                prompt, model=model_to_use, max_output_tokens=2048,
                purpose="section", context={"topic": heading},
            )
            expanded_draft += f"\n\n{sanitize_html(new_content)}"
        except llm.LLMError as e:
            logger.error("Não foi possível expandir a seção: %s", e)

    return {
        "draft": expanded_draft,
        "recursive_sections": [], # Clear queue
        "current_phase": "reviewing",
        "messages": [{"role": "expander", "content": f"Expandidas {len(sections_to_expand)} seções para maior profundidade."}]
    }
