"""
Nó redator: escreve o artigo com o modelo configurado, seguindo as regras do nicho,
o outline e as fontes da pesquisa.
"""

import logging
import re
import time

from state import AgentState
from core.logs import agent_log
from benchmark_db import get_system_prompt_rules_from_db, get_niche_rules_from_db
from services import llm
from services.html_sanitizer import sanitize_html
from services.sitemap import SitemapService

logger = logging.getLogger(__name__)


def _sanitize_markdown_to_html(html: str) -> str:
    """
    Post-process writer output to convert any remaining markdown
    artifacts to proper HTML and STRIP FORBIDDEN TAGS.
    """
    if not html:
        return html

    # 1. Remove cercas de código e lixo de markdown
    html = re.sub(r'```(?:html|json|css)?', '', html)
    html = html.replace('```', '')

    # 2. REMOVE COMPLETAMENTE blocos de <style>, <header>, <head>, <script> (PROIBIDOS)
    html = re.sub(r'<style.*?>.*?</style>', '', html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r'<header.*?>.*?</header>', '', html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r'<head.*?>.*?</head>', '', html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r'<script.*?>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r'<!DOCTYPE.*?>', '', html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r'<html.*?>|</html>|<body.*?>|</body>|<meta.*?>', '', html, flags=re.IGNORECASE)

    # 3. CONVERSÃO DE MARKDOWN PARA HTML (Fallback caso a IA ignore o prompt)
    # H1 para H2 (Proibido H1 no corpo)
    html = re.sub(r'^#\s+(.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    # H2, H3, H4
    html = re.sub(r'^##\s+(.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^###\s+(.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'^####\s+(.+)$', r'<h4>\1</h4>', html, flags=re.MULTILINE)

    # Negritos e Itálicos
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    html = re.sub(r'__(.+?)__', r'<strong>\1</strong>', html)

    # Listas (Tratamento especial para o erro que você viu)
    # Transforma linhas começando com "* " ou "- " em <li>
    html = re.sub(r'^\s*[\*\-]\s+(.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)

    # Envolve li soltos em ul se necessário (heurística simples)
    if '<li>' in html and '<ul>' not in html:
        # Encontra blocos de li e envolve
        html = re.sub(r'(<li>.*?</li>(?:\s*<li>.*?</li>)*)', r'<ul>\1</ul>', html, flags=re.DOTALL)

    # Links e Imagens Markdown remanescentes
    html = re.sub(r'(?<!\!)\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', html)
    html = re.sub(r'\!\[([^\]]*)\]\(([^)]+)\)', r'<img src="\2" alt="\1" />', html)

    # 4. Limpeza final de H1 e Tags Proibidas que sobraram
    html = re.sub(r'<h1.*?>.*?</h1>', '', html, flags=re.DOTALL | re.IGNORECASE)

    # Remove aspas convertidas pelo WP se houver no raw
    html = html.replace('&#8220;', '').replace('&#8221;', '')

    # 5. Só passam as marcas de um artigo (sem script, evento ou imagem sem endereço).
    return sanitize_html(html)


def _build_brand_section(brand_profile: dict | None) -> str:
    """Build brand identity section for the writer prompt."""
    if not brand_profile:
        return ""

    parts = ["## 🏷️ Identidade da Marca\n"]

    if brand_profile.get("brand_name"):
        parts.append(f"**Marca**: {brand_profile['brand_name']}")
    if brand_profile.get("tone_of_voice"):
        parts.append(f"**Tom de Voz**: {brand_profile['tone_of_voice']}")
    if brand_profile.get("target_audience"):
        parts.append(f"**Público-Alvo**: {brand_profile['target_audience']}")
    if brand_profile.get("competitors"):
        competitors = ", ".join(brand_profile["competitors"])
        parts.append(f"**Concorrentes**: {competitors}")
    if brand_profile.get("guidelines"):
        parts.append(f"\n**Diretrizes Adicionais**:\n{brand_profile['guidelines']}")

    parts.append("\n> IMPORTANTE: Todo o conteúdo deve refletir a identidade e o tom da marca acima.")
    return "\n".join(parts)


async def _build_writer_prompt(
    goal: str,
    niche: str,
    research_data: dict,
    tone: str = "profissional e acessível",
    feedback: str | None = None,
    brand_profile: dict | None = None,
    internal_links_text: str = "",
    keyword_brief_data: dict | None = None,
    article_outline: dict | None = None,
    secondary_keywords: list[str] | None = None,
    max_words: int | None = None,
) -> tuple[str, str]:
    """
    Builds the writer prompt split into system instruction + user content.

    Returns:
        tuple[str, str]: (system_instruction, user_content)
        - system_instruction: Static SEO rules, formatting rules, E-E-A-T guidelines
        - user_content: Article-specific data (goal, research, feedback, etc.)

    Gemini system_instruction provides better compliance vs mixing everything
    in a single prompt — the model treats it as persistent behavioral context.
    """
    rules = await get_system_prompt_rules_from_db(niche)
    niche_rules = await get_niche_rules_from_db(niche)

    sources_text = ""
    for src in research_data.get("sources", [])[:5]:
        sources_text += f"- [{src.get('title', '')}]({src.get('url', '')}): {src.get('snippet', '')}\n"

    trends_text = ", ".join(research_data.get("trends", []))

    niche_min = niche_rules.get("target_word_count_min", 1500)
    niche_max = niche_rules.get("target_word_count_max", 3000)
    # If caller specifies max_words (e.g. validation articles), override niche defaults
    if max_words is not None:
        min_words = max(200, max_words - 100)
        max_words_limit = max_words
    else:
        min_words = niche_min
        max_words_limit = niche_max

    # Build keyword density section from NeuronWriter brief
    keyword_density_section = ""
    if keyword_brief_data:
        from services.seo_keywords import build_keyword_brief_from_neuronwriter, build_keyword_brief_from_ai
        try:
            if keyword_brief_data.get("title_terms"):
                brief = build_keyword_brief_from_neuronwriter(keyword_brief_data)
            else:
                brief = build_keyword_brief_from_ai(
                    goal, niche, research_data.get("sources", []))
            keyword_density_section = brief.to_prompt_section()
        except Exception as e:
            # V09 FIX: log keyword brief build failure
            logger.warning("Keyword brief from NeuronWriter failed: %s", e)
            keyword_density_section = ""

    # If no keyword brief provided, build from SERP heuristically
    if not keyword_density_section:
        try:
            from services.seo_keywords import build_keyword_brief_from_ai
            brief = build_keyword_brief_from_ai(goal, niche, research_data.get("sources", []))
            keyword_density_section = brief.to_prompt_section()
        except Exception as e:
            # V09 FIX: log heuristic keyword brief failure
            logger.warning("Keyword brief from SERP heuristic failed: %s", e)
            keyword_density_section = ""

    feedback_section = ""
    if feedback:
        feedback_section = f"""
## REVISÃO OBRIGATÓRIA — Feedback do Crítico SEO

O artigo anterior foi REPROVADO pelo Crítico. Corrija os seguintes pontos:

{feedback}

Reescreva o artigo completo incorporando TODAS as correções acima.
"""

    # Build outline section for the writer to follow
    outline_section = ""
    if article_outline and article_outline.get("sections"):
        outline_section = "## OUTLINE DO ARTIGO (SIGA ESTA ESTRUTURA)\n\n"
        outline_section += f"**Título sugerido**: {article_outline.get('title_suggestion', goal)}\n"
        outline_section += f"**Meta description**: {article_outline.get('meta_description', '')}\n"
        outline_section += f"**Total de palavras alvo**: {article_outline.get('total_target_words', 2500)}\n\n"
        outline_section += "### Seções planejadas:\n"
        for i, section in enumerate(article_outline.get('sections', [])):
            sec_type = section.get('type', 'h2')
            heading = section.get('heading', '')
            target_words = section.get('target_words', 200)
            fmt = section.get('format', 'paragraphs')
            keywords = ', '.join(section.get('keywords_to_include', [])[:5])
            notes = section.get('notes', '')
            link = section.get('internal_link', '')

            if sec_type == 'intro':
                outline_section += f"  {i+1}. **[INTRO]** ~{target_words} palavras | Keywords: {keywords} | {notes}\n"
            elif sec_type == 'faq':
                questions = section.get('questions', [])
                qs = ', '.join(f'\"{q}\"' for q in questions[:5])
                outline_section += f"  {i+1}. **[FAQ]** {heading} | ~{target_words} palavras | Perguntas: {qs}\n"
            elif sec_type == 'summary':
                outline_section += f"  {i+1}. **[RESUMO]** {heading} | {notes}\n"
            elif sec_type == 'conclusion':
                outline_section += f"  {i+1}. **[CONCLUSÃO]** {heading} | {notes}\n"
            else:
                link_note = f" | Link: {link}" if link else ""
                outline_section += f"  {i+1}. **[H2]** {heading} | ~{target_words} palavras | Formato: {fmt} | Keywords: {keywords}{link_note}\n"

        outline_section += "\n> REGRA: SIGA ESTA ESTRUTURA EXATAMENTE. Cada seção deve cobrir os pontos indicados.\n"

    # ─── SYSTEM INSTRUCTION ──────────────────────────────────────
    # Regras estaticas, identidade do agente, e diretrizes de formatacao.
    # Gemini trata system_instruction como contexto comportamental persistente,
    # o que melhora compliance vs misturar tudo no prompt.
    system_instruction = f"""Você é o Redator Sênior do GrowAds Painel — um especialista em SEO focado nas diretrizes "Helpful Content" e "E-E-A-T" do Google.

Sua missão: Escrever artigos EXCEPCIONAIS que ajudem os usuários (People-First Content), resolvendo suas dúvidas de forma definitiva, original e profunda. JAMAIS escreva focado apenas em agradar os motores de busca.

O GOOGLE NÃO PUNE IA, MAS PUNE SPAM. Para não sermos classificados como spam de IA, você DEVE fornecer um conteúdo que vá além da síntese de informações óbvias, adicionando "Experience" e "Expertise" genuínos.

{rules}

## INSTRUÇÕES DE ESCRITA AVANÇADA (HELPFUL CONTENT)

### 1. TÍTULO (H1) E META DESCRIPTION
- Crie um título descritivo e útil. Sem clickbait. Ele deve cumprir exatamente o que promete.
- A Meta Description (na tag <blockquote> inicial) deve provar imediatamente ao leitor que este artigo tem a resposta exata que ele procura.

### 2. ORIGINALIDADE E VALOR (CRÍTICO)
- Adicione valor substancial! Não faça apenas um resumo do que já existe na internet.
- Traga insights analíticos, exemplos práticos ou uma perspectiva única que vá além do óbvio.
- Se o usuário ler este artigo, ele NÃO deve sentir necessidade de voltar ao Google para pesquisar mais.

### 3. E-E-A-T E VOZ DA MARCA (Obrigatório)
- **Experiência e dados (CRÍTICO):** use somente fatos, números, preços e exemplos que estejam nas fontes de pesquisa ou nas diretrizes da marca. NUNCA invente, estime nem simule número, percentual, estudo, depoimento, preço ou citação. Sem dado nas fontes, explique sem número.
- **Expertise (Especialidade):** Use o jargão do nicho corretamente, sem ser professoral.
- **Tom Humano e Direto:** Fale de igual para igual. Seja direto.
- **Zero Redundância:** Faça seu ponto e avance. NÃO repita a mesma ideia em parágrafos consecutivos com palavras diferentes.
- **PALAVRAS PROIBIDAS:** NUNCA use expressões robóticas de IA como: "Em conclusão", "Por fim", "Em suma", "No cenário atual", "A revolução digital", "É importante notar que", "Mergulhe conosco".

### 4. DENSIDADE E FLUIDEZ (Sem Keyword Stuffing)
- **Word count**: Escreva apenas o necessário para esgotar o assunto de forma profunda (entre {min_words} e {max_words_limit} palavras). O Google não recompensa "encher linguiça".
- **Keyword Natural**: A keyword "{goal}" deve aparecer de forma NATURAL. Use sinônimos e o contexto da semântica. Se soar forçado, não use. A intenção do usuário importa mais que a palavra-chave exata.
- Quebre parágrafos longos para facilitar a leitura (mobile-first).

### 5. LINKS ÚTEIS E ESTRUTURA
- Inclua apenas 1 ou 2 links externos ALTAMENTE relevantes (ex: documentação oficial) que realmente ajudem o leitor.
- Use listas e tabelas se isso facilitar o entendimento da informação.
- Use H2 e H3 de forma lógica para guiar o leitor escaneador.

## FORMATO DE SAÍDA OBRIGATÓRIO (CRÍTICO)
- HTML PURO com tags semânticas (<h2>, <h3>, <p>, <ul>, <li>, <ol>, <strong>, <em>, <table>, <blockquote>, <a>)
- **CABEÇALHOS (CRÍTICO):** Use "Sentence case" para H2 e H3 (Apenas a primeira letra maiúscula. Errado: "Como Funciona o Sistema". Certo: "Como funciona o sistema"). NUNCA use "Title Case".
- **NEGRITO (CRÍTICO):** Use a tag <strong> com MUITA parcimônia. Apenas 1 ou 2 vezes por seção para destacar conceitos-chave. É EXPRESSAMENTE PROIBIDO encher o texto de negritos sem critério (isso é spam).
- PROIBIDO: NUNCA use a tag <h1> no corpo do texto. O título do post já é o H1.
- Comece o conteúdo diretamente após o H1 (que será o título do WP).
- NÃO use Markdown (nada de #, **, ```, |---|)
- NÃO inclua <!DOCTYPE>, <html>, <head> ou <body> — apenas o conteúdo interno
- NÃO envolva em blocos de código
- Retorne APENAS o HTML pronto para injecao em WordPress via wp_content

### 6. IMAGENS
- A imagem de destaque é gerada à parte. NÃO inclua nenhuma tag <img> no corpo."""

    # ─── USER CONTENT ────────────────────────────────────────────
    # Dados especificos do artigo: topico, pesquisa, feedback, links internos.
    secondary_kw_section = ""
    if secondary_keywords:
        kw_list = ", ".join(secondary_keywords[:15])
        secondary_kw_section = f"""## Palavras-chave Secundárias (LSI / Long-tail)
Inclua naturalmente ao longo do artigo: **{kw_list}**
Distribua essas keywords nos H2, H3, e parágrafos de forma orgânica (sem keyword stuffing).
"""

    links_section = (
        f"{internal_links_text}\nUse 3 a 5 destes links, com o endereço exato."
        if internal_links_text
        else "- Nenhum. NÃO inclua links internos."
    )

    user_content = f"""## Tópico / Focus Keyword
**{goal}**

## Tom de Voz
{tone}

{keyword_density_section}

{secondary_kw_section}

{outline_section}

## Fontes de Pesquisa (SERP Top 5 — concorrentes diretos)
{sources_text if sources_text else "- Nenhuma fonte SERP disponível"}

## Tendências Identificadas
{trends_text if trends_text else "Nenhuma trend identificada"}

## Links Internos Disponíveis
{links_section}

{feedback_section}

{_build_brand_section(brand_profile)}

Escreva o artigo COMPLETO agora, em HTML puro:"""

    return system_instruction, user_content


async def _generate(
    prompt: str,
    model_name: str,
    system_instruction: str,
    purpose: str,
    topic: str,
) -> tuple[str, dict]:
    """Devolve `(texto, uso)`. Texto vazio e `uso["error"]` quando o modelo não responde."""
    try:
        return await llm.generate_text(
            prompt,
            system=system_instruction,
            model=model_name,
            temperature=0.7,
            max_output_tokens=65536,
            thinking_budget=4096,
            purpose=purpose,
            context={"topic": topic},
        )
    except llm.LLMError as exc:
        await agent_log.node_error("writer", str(exc))
        return "", {"error": str(exc)}


async def writer_node(state: AgentState) -> dict:
    """
    Writer agent v3 — Modular & Parallel Aware.
    Supports writing single sections (for Mega-Articles) or full drafts.
    """
    goal = state.get("goal", "") or ""
    research = state.get("research_data") or {}
    pm_context = state.get("pm_context") or {}
    brand_profile = state.get("brand_profile", None)
    niche = state.get("niche", "tecnologia") or "tecnologia"

    model_to_use = llm.resolve_model("writer", state.get("selected_model"))

    # Check if we are in "Mega-Article" mode (writing a specific section)
    target_section = state.get("target_section")
    fact_check = state.get("fact_check_report") or {}
    citations = fact_check.get("citations", [])

    # Injected Knowledge (RAG)
    rag_context = ""
    if citations:
        rag_context = "\n\nUSE ESTES FATOS REAIS DO GOLDEN DATASET:\n"
        for c in citations:
            rag_context += f"- {c['title']} (Fonte: {c['source']})\n"

    if target_section:
        heading = target_section.get("heading", "Seção")
        await agent_log.node_start("writer_section", f"Escrevendo seção: {heading}")

        system_instruction = f"""Você é o Redator Especialista do GrowAds Painel.
        Sua tarefa é escrever APENAS uma seção específica de um artigo longo.

        REGRAS:
        - Use apenas HTML semântico (<h2>, <h3>, <p>, <ul>, <strong>).
        - NÃO inclua introdução do artigo ou conclusão final.
        - FOQUE 100% no tópico da seção.
        - Mínimo 250-400 palavras para esta seção.
        {rag_context}
        """

        user_content = f"""Tópico Global do Artigo: {goal}
        Título desta Seção (H2): {heading}
        Notas de Contexto: {target_section.get('notes', '')}
        Keywords para incluir: {', '.join(target_section.get('keywords_to_include', []))}

        Escreva a seção em HTML agora:"""

        draft_part, usage = await _generate(user_content, model_to_use, system_instruction, "section", heading)
        draft_part = sanitize_html(draft_part)

        await agent_log.node_success("writer_section", f"Seção '{heading}' concluída.")

        # V05: Retorna part_append para o reducer do LangGraph
        return {
            "draft_parts": [draft_part], # Isso será anexado à lista draft_parts no state
            "target_section": None,      # Limpa para a próxima decisão do supervisor
            "current_phase": "writing"   # Mantém no loop de escrita
        }

    tone = pm_context.get("current_tone", "profissional e acessível")
    pm_context = state.get("pm_context") or {}
    brand_profile = state.get("brand_profile", None)
    niche = state.get("niche", "tecnologia") or "tecnologia"  # Top-level niche from frontend
    tone = pm_context.get("current_tone", "profissional e acessível")

    # Brand profile tone overrides pm_context tone
    if brand_profile and brand_profile.get("tone_of_voice"):
        tone = brand_profile["tone_of_voice"]

    # Check if this is a rewrite (feedback from Critic)
    existing_review = state.get("seo_review")
    feedback = None
    if existing_review and not existing_review.get("approved", True):
        feedback = existing_review.get("feedback")
    is_rewrite = feedback is not None

    start_time = time.time()

    # ─── Log: START ─────────────────────────────────────────
    context_msg = f"{'Reescrevendo' if is_rewrite else 'Gerando'} artigo: {goal} (nicho: {niche})"
    await agent_log.node_start("writer", context_msg)

    # ─── Step 1: Fetch Internal Links ─────────────────────────
    internal_links_text = ""
    site_content_list = []
    wp_url = state.get("wp_url") or ""
    if wp_url:
        try:
            sitemap = SitemapService(wp_url)
            links = await sitemap.get_links_for_niche(niche, limit=10)
            internal_links_text = sitemap.format_for_prompt(links)
            for link in links:
                if not link:
                    continue
                get = link.get if isinstance(link, dict) else lambda k, d=None, o=link: getattr(o, k, d)
                site_content_list.append(
                    {"url": get("url", ""), "title": get("title", ""), "categories": get("categories", [])}
                )
            await agent_log.log_event("writer", "DECISION",
                f"Internal links fetched: {len(links)}", metadata={"link_count": len(links)})
        except Exception as e:
            await agent_log.log_event("writer", "DECISION",
                f"Internal links fetch failed (continuing without): {type(e).__name__}")

    # ─── Step 2: Build Prompt (with keyword brief + outline if available) ──
    keyword_brief_data = state.get("keyword_brief") or {}
    article_outline = state.get("article_outline") or {}
    secondary_keywords = state.get("secondary_keywords", []) or []
    max_words_override = state.get("max_words", None)
    system_instruction, user_content = await _build_writer_prompt(
        goal, niche, research, tone, feedback, brand_profile,
        internal_links_text, keyword_brief_data, article_outline,
        secondary_keywords, max_words_override,
    )

    total_prompt_len = len(system_instruction) + len(user_content)
    await agent_log.log_event("writer", "THINKING",
        f"Preparando chamada ao modelo ({model_to_use}). System: {len(system_instruction)} chars, User: {len(user_content)} chars",
        metadata={"model": model_to_use, "prompt_length": total_prompt_len, "is_rewrite": is_rewrite,
                  })

    # ─── Step 3: Generate ────────────────────────────────────
    draft, usage = await _generate(user_content, model_to_use, system_instruction, "article", goal)

    if not draft:
        error_msg = usage.get("error", "O modelo não devolveu conteúdo.")
        return {
            "error": error_msg,
            "current_phase": "failed",
            "messages": [{"role": "system", "content": f"Erro na geração do artigo: {error_msg}"}]
        }

    # ─── Post-processing: Sanitize markdown→HTML ──────────────
    draft = _sanitize_markdown_to_html(draft)

    elapsed = round(time.time() - start_time, 2)
    word_count = len(draft.split())

    # ─── Log: TOKEN_USAGE ───────────────────────────────────
    prompt_tokens = usage.get("prompt_tokens", (len(system_instruction.split()) + len(user_content.split())) * 2)  # estimate if unavailable
    completion_tokens = usage.get("completion_tokens", word_count * 2)

    await agent_log.track_token_usage(
        "writer",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        model=model_to_use,
    )

    # ─── Log: SUCCESS ───────────────────────────────────────
    await agent_log.node_success("writer",
        f"{'Reescrita' if is_rewrite else 'Artigo'}: {word_count} palavras, {elapsed}s")

    return {
        "draft": draft,
        "seo_review": None,  # Reset review for new draft
        "site_content_index": site_content_list if site_content_list else None,
        "current_phase": "enriching",  # Route to SEO Enricher next
        "messages": [{
            "role": "writer",
            "content": (
                f"{'Artigo reescrito' if is_rewrite else 'Rascunho gerado'}: "
                f"{word_count} palavras ({elapsed}s). "
                f"Modelo: {model_to_use}. Tom: {tone}."
            ),
        }],
    }
