"""
Content Squad
========================
Specialized agents for content production:
- Outline Architect: Plans article structure with keyword placement
- Content Writer: Writes following the outline (existing writer.py enhanced)
- SEO Enricher: Post-processing (existing seo_enricher.py)

The Outline Architect is the key differentiator — it plans
the entire article structure BEFORE writing, ensuring:
- NeuronWriter keyword terms are distributed across H2s
- FAQ section is pre-planned with SERP questions
- Internal links are pre-mapped to sections
- Tables/lists are planned strategically
"""

import json
import logging

from core.logs import agent_log
from services import llm

logger = logging.getLogger("growads.squads.content")

# system_instruction estática — regras de formato do Outline Architect
OUTLINE_SYSTEM_INSTRUCTION = """Você é o Arquiteto de Conteúdo do GrowAds Painel.
Sua missão é criar outlines detalhados e estruturados para artigos SEO de alto desempenho.

Regras obrigatórias:
1. Responda SEMPRE em JSON válido, sem markdown, sem explicação.
2. Distribua TODOS os termos H2 entre os headings.
3. Mínimo 8 seções H2 + FAQ + Summary + Conclusion.
4. Inclua pelo menos 1 seção com formato "table" e 1 com "steps".
5. A seção FAQ deve usar perguntas reais do Google PAA.
6. Total de palavras entre 2000-3000.
7. Mapeie links internos para seções relevantes.
8. Todos os textos em Português do Brasil."""


# ─────────────────────────────────────────────────────────────
# Sub-Agent 1: Outline Architect
# ─────────────────────────────────────────────────────────────

async def outline_architect_run(
    goal: str,
    niche: str,
    keyword_brief: dict,
    research_data: dict,
    site_content: list[dict],
    tone: str = "profissional e acessível",
    selected_model: str | None = None,
) -> dict:
    """
    Creates a detailed article outline with:
    - H2/H3 structure with keyword placement plan
    - Word count targets per section
    - Internal link placement per section
    - FAQ questions pre-mapped
    - Table/list sections identified
    """
    await agent_log.node_start("outline_architect", f"Architecting outline: {goal}")

    # Build keyword context
    h2_terms = keyword_brief.get("h2_terms", [])
    basic_terms = keyword_brief.get("basic_terms", {})
    extended_terms = keyword_brief.get("extended_terms", {})
    faq_questions = keyword_brief.get("faq_questions_from_serp", [])
    serp_questions = research_data.get("serp_questions", [])

    # Combine FAQ sources
    all_faq = faq_questions.copy()
    for sq in serp_questions:
        q = sq.get("question", "")
        if q and q not in all_faq:
            all_faq.append(q)

    # Build internal links reference
    links_ref = ""
    for link in site_content[:15]:
        title = link.get('title', '') if isinstance(link, dict) else getattr(link, 'title', '')
        url = link.get('url', '') if isinstance(link, dict) else getattr(link, 'url', '')
        links_ref += f"- [{title}]({url})\n"

    # Build SERP competitor structure reference
    sources_ref = ""
    for src in research_data.get("sources", [])[:5]:
        sources_ref += f"- #{src.get('position', '?')}: {src.get('title', '')}\n"

    # Prompt agora contém apenas dados do usuário — regras vão em system_instruction
    prompt = f"""Crie um OUTLINE DETALHADO para um artigo sobre "{goal}" no nicho "{niche}".

## DADOS DA PESQUISA

### Concorrentes no Google (Top 5):
{sources_ref if sources_ref else "Nenhum dado SERP disponível"}

### Termos para H2 headers (obrigatório distribuir):
{', '.join(h2_terms[:15])}

### Termos básicos (obrigatório incluir no corpo):
{', '.join(list(basic_terms.keys())[:10])}

### Termos extended (incluir 1x cada):
{', '.join(list(extended_terms.keys())[:20])}

### FAQ do Google "People Also Ask":
{chr(10).join(f'- {q}' for q in all_faq[:8]) if all_faq else 'Nenhuma'}

### Links internos disponíveis para usar:
{links_ref if links_ref else "Nenhum link interno disponível"}

## TOM DE VOZ
{tone}

## ESTRUTURA JSON ESPERADA

{{
  "title_suggestion": "Título H1 criativo com keyword (max 60 chars)",
  "meta_description": "Meta description 150-160 chars com CTA",
  "total_target_words": 2500,
  "sections": [
    {{
      "type": "intro",
      "heading": null,
      "target_words": 150,
      "keywords_to_include": ["termo1", "termo2"],
      "notes": "Hook potente, keyword no 1o parágrafo"
    }},
    {{
      "type": "h2",
      "heading": "O que e [Termo H2]?",
      "target_words": 250,
      "keywords_to_include": ["termo1", "termo2"],
      "format": "paragraphs",
      "internal_link": "URL do link interno a usar nesta seção",
      "notes": "Explicar conceito com exemplo prático"
    }},
    {{
      "type": "h2",
      "heading": "Como [Termo H2] Funciona na Prática?",
      "target_words": 300,
      "keywords_to_include": ["termo1"],
      "format": "steps",
      "notes": "Passo a passo com H3 sub-headings"
    }},
    {{
      "type": "h2",
      "heading": "Comparação: Melhores [Ferramentas]",
      "target_words": 200,
      "keywords_to_include": ["termo1"],
      "format": "table",
      "notes": "Tabela comparativa com 4-5 itens"
    }},
    {{
      "type": "faq",
      "heading": "Perguntas Frequentes sobre {goal}",
      "target_words": 300,
      "questions": ["Pergunta 1?", "Pergunta 2?", "Pergunta 3?"],
      "notes": "Respostas diretas para featured snippets"
    }},
    {{
      "type": "summary",
      "heading": "Resumo: Pontos-Chave",
      "target_words": 100,
      "notes": "5-7 bullet points dos takeaways principais"
    }},
    {{
      "type": "conclusion",
      "heading": "Conclusão",
      "target_words": 100,
      "notes": "CTA claro + resumo valor"
    }}
  ]
}}

Retorne APENAS o JSON:"""

    try:
        text, _usage = await llm.generate_text(
            prompt,
            system=OUTLINE_SYSTEM_INSTRUCTION,
            model=llm.resolve_model("outline", selected_model),
            temperature=0.4,
            max_output_tokens=4096,
            thinking_budget=2048,
            json_mode=True,
            purpose="outline",
            context={"topic": goal},
        )
        outline = json.loads(llm.strip_code_fence(text))
        if not isinstance(outline, dict) or not isinstance(outline.get("sections"), list):
            raise ValueError("outline sem seções")
    except (llm.LLMError, ValueError) as exc:
        await agent_log.node_error("outline_architect", f"Outline padrão em uso: {type(exc).__name__}")
        return _fallback_outline(goal, h2_terms, all_faq)

    await agent_log.node_success("outline_architect",
        f"Outline: {len(outline['sections'])} sections, "
        f"{outline.get('total_target_words', 0)} target words")
    return outline


def _fallback_outline(goal: str, h2_terms: list, faq_questions: list) -> dict:
    """Generate a basic outline when AI is unavailable."""
    sections = [
        {"type": "intro", "heading": None, "target_words": 150,
         "keywords_to_include": h2_terms[:3], "notes": "Hook + keyword"},
    ]

    for i, term in enumerate(h2_terms[:8]):
        fmt = "table" if i == 3 else ("steps" if i == 5 else "paragraphs")
        sections.append({
            "type": "h2",
            "heading": f"{term.title()} - {goal}",
            "target_words": 250,
            "keywords_to_include": [term],
            "format": fmt,
            "notes": f"Detalhar {term}",
        })

    if faq_questions:
        sections.append({
            "type": "faq",
            "heading": f"Perguntas Frequentes sobre {goal}",
            "target_words": 300,
            "questions": faq_questions[:5],
            "notes": "FAQ para featured snippets",
        })

    sections.append({
        "type": "summary", "heading": "Resumo: Pontos-Chave",
        "target_words": 100, "notes": "Bullet points",
    })
    sections.append({
        "type": "conclusion", "heading": "Conclusão",
        "target_words": 100, "notes": "CTA final",
    })

    return {
        "title_suggestion": goal,
        "meta_description": f"Guia sobre {goal}: o que é, como começar e o que conferir.",
        "total_target_words": 2500,
        "sections": sections,
    }


# ─────────────────────────────────────────────────────────────
# Squad Coordinator: Content Squad
# ─────────────────────────────────────────────────────────────

async def content_squad_run(state: dict) -> dict:
    """
    Run the Content Squad:
    1. Outline Architect creates article plan
    2. Returns outline for Writer to follow

    The Writer node (writer.py) is enhanced to consume the outline.
    The SEO Enricher (seo_enricher.py) post-processes the output.
    """
    goal = state.get("goal", "")
    niche = state.get("niche", "tecnologia")
    keyword_brief = state.get("keyword_brief", {})
    research_data = state.get("research_data", {})
    site_content = state.get("site_content_index", [])
    brand_profile = state.get("brand_profile", None)
    selected_model = state.get("selected_model")
    tone = "profissional e acessível"
    if brand_profile and brand_profile.get("tone_of_voice"):
        tone = brand_profile["tone_of_voice"]

    await agent_log.node_start("content_squad", f"Content Squad: {goal}")

    # ── Step 1: Build Outline ──
    outline = await outline_architect_run(
        goal, niche, keyword_brief, research_data, site_content, tone,
        selected_model=selected_model,
    )

    await agent_log.node_success("content_squad",
        f"Outline ready: {len(outline.get('sections', []))} sections")

    return {
        "article_outline": outline,
        "messages": [{
            "role": "content_squad",
            "content": (
                f"Content Squad: Outline ready with "
                f"{len(outline.get('sections', []))} sections, "
                f"target {outline.get('total_target_words', 0)} words."
            ),
        }],
    }
