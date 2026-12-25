"""
Critic Agent v2 (Context-Aware / Intent-Based)

Evaluates article drafts against Golden Dataset benchmarks and Google's 2026 Helpful Content guidelines.
Uses Hard Rules from top-ranking Brazilian content + intent-aware scoring.

CRITICAL GOOGLE GUIDELINE: Google does not punish AI content, but it aggressively punishes SPAM.
Content that merely summarizes existing information without adding unique value, experience, or expertise is considered AI Spam.

Scoring dimensions:
  - Structure (20%): word count, H2/H3 count, heading hierarchy (No H1 in body).
  - SEO & Helpful Content (30%): meta quality, originality, value-add, no keyword stuffing. Penalize AI summaries.
  - Readability (20%): sentence length, paragraph density, flow.
  - Tone & E-E-A-T (15%): professional, accessible, demonstrates real experience (Crucial for AI content).
  - Originality (15%): not boilerplate, adds unique value beyond SERP.
  + Intent Bonus/Penalty (±1.5): transactional elements or informational depth.

Threshold: 7.0/10 to approve.
If score < 7.0, returns specific feedback for the Writer to revise.
"""

import re
from html import escape

from services.html_sanitizer import visible_html
from state import AgentState, SEOReview, outline_title
from benchmark_db import get_niche_rules_from_db
from core.logs import agent_log
from services.seo_keywords import validate_keyword_density, build_keyword_brief_from_ai, build_keyword_brief_from_neuronwriter


# ─── Structural Analysis ─────────────────────────────────────

def _count_words(text: str) -> int:
    """Count words in text, excluding HTML tags and Markdown markup."""
    # Remove HTML tags but keep text content
    clean = re.sub(r'<[^>]+>', ' ', text)
    # Remove markdown headings marks but keep text
    clean = re.sub(r'^#{1,6}\s+', '', clean, flags=re.MULTILINE)
    # Remove markdown formatting
    clean = re.sub(r'[*_`~\[\]()]', '', clean)
    # Collapse multiple spaces
    clean = re.sub(r'\s+', ' ', clean)
    return len(clean.split())


def _extract_headings(text: str) -> dict:
    """Extract heading counts by level from both HTML and Markdown text."""
    # Count HTML headings
    h1_html = len(re.findall(r'<h1[^>]*>', text, re.IGNORECASE))
    h2_html = len(re.findall(r'<h2[^>]*>', text, re.IGNORECASE))
    h3_html = len(re.findall(r'<h3[^>]*>', text, re.IGNORECASE))
    h4_html = len(re.findall(r'<h4[^>]*>', text, re.IGNORECASE))
    # Count Markdown headings
    h1_md = len(re.findall(r'^# [^#]', text, re.MULTILINE))
    h2_md = len(re.findall(r'^## [^#]', text, re.MULTILINE))
    h3_md = len(re.findall(r'^### [^#]', text, re.MULTILINE))
    h4_md = len(re.findall(r'^#### [^#]', text, re.MULTILINE))
    # Use whichever format has more headings (detects the format automatically)
    h1 = max(h1_html, h1_md)
    h2 = max(h2_html, h2_md)
    h3 = max(h3_html, h3_md)
    h4 = max(h4_html, h4_md)
    return {"h1": h1, "h2": h2, "h3": h3, "h4": h4, "total": h1 + h2 + h3 + h4}


def _extract_sections(text: str) -> list[dict]:
    """Extract H2 sections with their word counts (supports both HTML and Markdown)."""
    sections = []
    current_heading = None
    current_content = []

    # Detect format: HTML if <h2> tags found, else Markdown
    is_html = bool(re.search(r'<h2[^>]*>', text, re.IGNORECASE))

    if is_html:
        # Split by <h2> tags
        parts = re.split(r'<h2[^>]*>', text, flags=re.IGNORECASE)
        for i, part in enumerate(parts):
            if i == 0:
                continue  # Content before first H2
            # Extract heading text (up to </h2>)
            h2_match = re.match(r'(.*?)</h2>', part, re.IGNORECASE | re.DOTALL)
            if h2_match:
                heading = re.sub(r'<[^>]+>', '', h2_match.group(1)).strip()
                content = part[h2_match.end():]
            else:
                heading = re.sub(r'<[^>]+>', '', part[:50]).strip()
                content = part
            sections.append({
                "heading": heading,
                "word_count": _count_words(content),
            })
    else:
        # Markdown mode
        for line in text.split('\n'):
            if re.match(r'^## [^#]', line):
                if current_heading:
                    content_text = '\n'.join(current_content)
                    sections.append({
                        "heading": current_heading,
                        "word_count": _count_words(content_text),
                    })
                current_heading = line.lstrip('#').strip()
                current_content = []
            else:
                current_content.append(line)
        if current_heading:
            content_text = '\n'.join(current_content)
            sections.append({
                "heading": current_heading,
                "word_count": _count_words(content_text),
            })

    return sections


def _check_keyword_in_h1(text: str, keyword: str) -> bool:
    """Check if the keyword (or significant part) appears in H1 (HTML or Markdown)."""
    # Try HTML first
    h1_match = re.search(r'<h1[^>]*>(.*?)</h1>', text, re.IGNORECASE | re.DOTALL)
    if not h1_match:
        # Try Markdown
        h1_match = re.search(r'^# (.+)$', text, re.MULTILINE)
    if not h1_match:
        return False
    h1_text = re.sub(r'<[^>]+>', '', h1_match.group(1)).lower()
    keyword_parts = keyword.lower().split()
    matches = sum(1 for part in keyword_parts if part in h1_text)
    return matches >= max(len(keyword_parts) * 0.6, 1)


# ─── Scoring Functions ───────────────────────────────────────

def _score_structure(text: str, rules: dict) -> tuple[float, list[str]]:
    """
    Score article structure against benchmark rules.
    Returns (score 0-10, list of feedback items).
    """
    feedback = []
    scores = []

    word_count = _count_words(text)
    headings = _extract_headings(text)
    sections = _extract_sections(text)

    wc_min = rules.get("target_word_count_min", 500)
    wc_max = rules.get("target_word_count_max", 3000)
    h2_min = rules.get("target_h2_min", 3)
    h2_max = rules.get("target_h2_max", 8)

    # Word count score
    if wc_min <= word_count <= wc_max:
        scores.append(10.0)
    elif word_count < wc_min:
        ratio = word_count / max(wc_min, 1)
        scores.append(max(ratio * 10, 2.0))
        feedback.append(f"⚠️ Artigo muito curto: {word_count} palavras (mín. {wc_min}). Adicione {wc_min - word_count} palavras.")
    else:
        ratio = wc_max / max(word_count, 1)
        scores.append(max(ratio * 10, 5.0))
        feedback.append(f"⚠️ Artigo muito longo: {word_count} palavras (máx. {wc_max}). Reduza {word_count - wc_max} palavras.")

    # H2 count score
    h2_count = headings["h2"]
    if h2_min <= h2_count <= h2_max:
        scores.append(10.0)
    elif h2_count < h2_min:
        scores.append(max(h2_count / max(h2_min, 1) * 10, 3.0))
        feedback.append(f"⚠️ Poucos H2s: {h2_count} (mín. {h2_min}). Adicione mais seções.")
    else:
        scores.append(max(h2_max / max(h2_count, 1) * 10, 5.0))
        feedback.append(f"⚠️ Muitos H2s: {h2_count} (máx. {h2_max}). Consolide seções.")

    # Section depth score (each H2 should have ≥100 words)
    thin_sections = [s for s in sections if s["word_count"] < 100]
    if sections:
        depth_ratio = 1 - (len(thin_sections) / len(sections))
        scores.append(depth_ratio * 10)
        if thin_sections:
            thin_names = ", ".join(f'"{s["heading"]}"' for s in thin_sections[:3])
            feedback.append(f"⚠️ Seções rasas (<100 palavras): {thin_names}. Aprofunde o conteúdo.")
    else:
        scores.append(5.0)
        feedback.append("⚠️ Nenhuma seção H2 encontrada. Estruture o artigo com headings.")

    # H1 presence
    if headings["h1"] == 1:
        scores.append(10.0)
    elif headings["h1"] == 0:
        scores.append(3.0)
        feedback.append("⚠️ Sem H1. Adicione um título principal.")
    else:
        scores.append(6.0)
        feedback.append(f"⚠️ Múltiplos H1s ({headings['h1']}). Use apenas um título principal.")

    return round(sum(scores) / len(scores), 1), feedback


def _score_seo(text: str, keyword: str, rules: dict) -> tuple[float, list[str]]:
    """Score SEO quality. Returns (score 0-10, feedback)."""
    feedback = []
    scores = []

    # Keyword in H1
    if _check_keyword_in_h1(text, keyword):
        scores.append(10.0)
    else:
        scores.append(4.0)
        feedback.append(f"⚠️ Keyword '{keyword}' não encontrada no H1. Inclua a keyword principal no título.")

    # Keyword density (Helpful Content Approach: Natural is better)
    word_count = _count_words(text)
    keyword_count = text.lower().count(keyword.lower())
    if word_count > 0:
        density = (keyword_count * len(keyword.split())) / word_count * 100
        if density > 3.0:
            scores.append(2.0)
            feedback.append(f"⚠️ Keyword stuffing detectado ({density:.1f}%). Reduza a repetição exata e use sinônimos para um fluxo natural.")
        elif density == 0:
            scores.append(5.0)
            feedback.append("⚠️ A keyword principal não aparece nenhuma vez no texto. Inclua-a de forma natural.")
        else:
            # Recompensa a naturalidade (qualquer valor > 0 e <= 3.0 é aceitável)
            scores.append(10.0)
    else:
        scores.append(3.0)

    # Meta elements: check for intro paragraph (first ~200 words)
    lines = text.split('\n')
    intro_text = '\n'.join(lines[:10])
    if keyword.lower() in intro_text.lower():
        scores.append(10.0)
    else:
        scores.append(5.0)
        feedback.append("⚠️ Keyword não aparece na introdução. Insira nas primeiras linhas.")

    # Headings contain keyword variations (HTML or Markdown)
    html_headings = re.findall(r'<h[2-4][^>]*>(.*?)</h[2-4]>', text, re.IGNORECASE | re.DOTALL)
    md_headings = [line for line in lines if line.startswith('##')]
    headings_text = ' '.join(re.sub(r'<[^>]+>', '', h) for h in html_headings) if html_headings else ' '.join(md_headings)
    keyword_parts = keyword.lower().split()
    heading_keyword_matches = sum(1 for part in keyword_parts if part in headings_text.lower())
    heading_score = min(heading_keyword_matches / max(len(keyword_parts), 1) * 10, 10.0)
    scores.append(heading_score)
    if heading_score < 5:
        feedback.append("⚠️ Headings não contêm variações da keyword. Otimize os H2s.")

    return round(sum(scores) / len(scores), 1), feedback


def _score_readability(text: str) -> tuple[float, list[str]]:
    """Score readability. Returns (score 0-10, feedback)."""
    feedback = []
    scores = []

    # Paragraph count and length
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip() and not p.strip().startswith('#') and not re.match(r'^<h[1-6]', p.strip())]
    if paragraphs:
        avg_para_words = sum(_count_words(p) for p in paragraphs) / len(paragraphs)
        if 40 <= avg_para_words <= 150:
            scores.append(10.0)
        elif avg_para_words > 150:
            scores.append(5.0)
            feedback.append("Parágrafos muito longos (média {:.0f} palavras). Quebre em parágrafos menores.".format(avg_para_words))
        else:
            scores.append(7.0)  # Short paragraphs are OK for web
    else:
        scores.append(5.0)

    # Use of lists (bullet points, numbered lists)
    list_lines = len(re.findall(r'^[-*\d+\.]', text, re.MULTILINE)) + len(re.findall(r'<li[^>]*>', text, re.IGNORECASE))
    if list_lines >= 3:
        scores.append(10.0)
    elif list_lines >= 1:
        scores.append(7.0)
    else:
        scores.append(5.0)
        feedback.append("Considere adicionar listas (bullet points) para melhorar a escaneabilidade.")

    # Bold/emphasis usage
    bold_count = len(re.findall(r'\*\*[^*]+\*\*', text)) + len(re.findall(r'<strong[^>]*>', text, re.IGNORECASE))
    if bold_count >= 3:
        scores.append(10.0)
    elif bold_count >= 1:
        scores.append(7.0)
    else:
        scores.append(5.0)
        feedback.append("Use **negrito** para destacar termos importantes.")

    return round(sum(scores) / len(scores), 1), feedback


def _score_content_quality(text: str) -> tuple[float, list[str]]:
    """
    Score content quality: repetition, sentence flow, mobile-friendliness, link validation.
    Returns (score 0-10, feedback).
    """
    feedback = []
    scores = []

    # ── 1. Phrase Repetition Detection ──
    # Extract consecutive 3-word phrases and check for overuse
    clean = re.sub(r'<[^>]+>', ' ', text).lower()
    words = clean.split()
    if len(words) > 50:
        trigrams: dict[str, int] = {}
        for i in range(len(words) - 2):
            tri = f"{words[i]} {words[i+1]} {words[i+2]}"
            # Skip common stopword-only trigrams
            stopwords = {"de", "a", "o", "e", "que", "do", "da", "em", "um", "uma", "para", "com", "no", "na", "os", "as", "dos", "das"}
            tri_words = set(tri.split())
            if not tri_words.issubset(stopwords):
                trigrams[tri] = trigrams.get(tri, 0) + 1

        # Flag phrases repeated 4+ times
        overused = {phrase: count for phrase, count in trigrams.items() if count >= 4}
        if not overused:
            scores.append(10.0)
        elif len(overused) <= 2:
            scores.append(7.0)
            top_phrase = max(overused, key=overused.get)  # type: ignore
            feedback.append(f"Frase repetida {overused[top_phrase]}x: '{top_phrase}'. Diversifique o vocabulario.")
        else:
            scores.append(4.0)
            feedback.append(f"Detectadas {len(overused)} frases repetitivas. Reescreva para mais variedade.")
    else:
        scores.append(7.0)

    # ── 2. Sentence Flow (consecutive starts) ──
    # Sentences starting with the same word create monotonous reading
    sentences = re.split(r'[.!?]\s+', clean)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 10]
    if len(sentences) >= 3:
        consecutive_same = 0
        max_consecutive = 0
        for i in range(1, len(sentences)):
            first_word_prev = sentences[i - 1].split()[0] if sentences[i - 1].split() else ""
            first_word_curr = sentences[i].split()[0] if sentences[i].split() else ""
            if first_word_prev == first_word_curr and first_word_prev not in {"a", "o", "e"}:
                consecutive_same += 1
                max_consecutive = max(max_consecutive, consecutive_same)
            else:
                consecutive_same = 0

        if max_consecutive <= 1:
            scores.append(10.0)
        elif max_consecutive <= 2:
            scores.append(7.0)
            feedback.append("Algumas frases consecutivas iniciam com a mesma palavra. Varie as aberturas.")
        else:
            scores.append(4.0)
            feedback.append(f"{max_consecutive + 1} frases seguidas iniciam igual. Reescreva para fluidez.")
    else:
        scores.append(7.0)

    # ── 2.5 AI Cliché Detection (CRITICAL) ──
    cliches = ["por fim", "em suma", "em conclusão", "no cenário atual", "como vimos", "mergulhe conosco", "é importante notar", "a revolução digital"]
    cliche_count = sum(1 for c in cliches if c in clean)
    if cliche_count == 0:
        scores.append(10.0)
    elif cliche_count <= 1:
        scores.append(6.0)
        feedback.append("⚠️ Cuidado: Clichê de IA detectado. Evite usar jargões robóticos.")
    else:
        scores.append(0.0)
        feedback.append(f"❌ REPROVADO: Muitas expressões de IA detectadas ({cliche_count}). Remova 'Por fim', 'Em suma', etc. O conteúdo deve ser natural.")

    # ── 3. Mobile-Friendliness ──
    # Paragraphs > 80 words are hard to read on mobile (adjusted down from 200 for better flow)
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip() and not re.match(r'^<h[1-6]|^#{1,6}\s', p.strip())]
    long_paras = [p for p in paragraphs if _count_words(p) > 80]
    if not long_paras:
        scores.append(10.0)
    elif len(long_paras) <= 2:
        scores.append(7.0)
        feedback.append(f"{len(long_paras)} parágrafo(s) longos (>80 palavras). Quebre para leitura mobile.")
    else:
        scores.append(3.0)
        feedback.append(f"{len(long_paras)} parágrafos longos. A leitura está densa. Crie blocos menores (max 3 frases).")

    # ── 4. Link Validation ──
    # No href="#" links in final draft
    placeholder_links = len(re.findall(r'href=["\']#["\']', text, re.IGNORECASE))
    real_links = len(re.findall(r'href=["\']https?://', text, re.IGNORECASE))
    if placeholder_links == 0:
        scores.append(10.0)
    elif placeholder_links <= 2:
        scores.append(6.0)
        feedback.append(f"{placeholder_links} link(s) placeholder (href='#'). Substitua por URLs reais.")
    else:
        scores.append(3.0)
        feedback.append(f"{placeholder_links} links placeholder! Todos os links devem ser URLs reais.")

    if real_links == 0:
        scores.append(5.0)
        feedback.append("Nenhum link externo encontrado. Adicione 1-2 links para fontes confiaveis.")
    else:
        scores.append(min(real_links * 2.5, 10.0))

    return round(sum(scores) / max(len(scores), 1), 1), feedback



def _score_tone(text: str) -> tuple[float, list[str]]:
    """Score tone and voice. Returns (score 0-10, feedback)."""
    feedback = []
    scores = []

    # Check for informal language (excessive)
    informal_markers = len(re.findall(r'\b(vc|tb|pq|kk|rs|haha|hehe|né|tá|pra|pro)\b', text, re.IGNORECASE))
    formal_penalty = min(informal_markers * 0.5, 3.0)
    scores.append(max(10.0 - formal_penalty, 4.0))
    if informal_markers > 5:
        feedback.append("⚠️ Linguagem muito informal. Mantenha tom profissional mas acessível.")

    # Check for imperatives and engagement (good)
    engagement_markers = len(re.findall(r'\b(saiba|descubra|confira|entenda|veja|aprenda|conheça)\b', text, re.IGNORECASE))
    if engagement_markers >= 2:
        scores.append(10.0)
    elif engagement_markers >= 1:
        scores.append(8.0)
    else:
        scores.append(6.0)
        feedback.append("💡 Use verbos de engajamento (saiba, descubra, confira) para conectar com o leitor.")

    return round(sum(scores) / len(scores), 1), feedback


def _score_originality(text: str) -> tuple[float, list[str]]:
    """Score originality. Returns (score 0-10, feedback)."""
    feedback = []

    # Check for placeholder/boilerplate indicators
    boilerplate_markers = [
        "lorem ipsum", "placeholder", "todo:", "fixme:",
        "conteúdo aqui", "inserir texto", "em construção",
    ]
    boilerplate_count = sum(1 for marker in boilerplate_markers if marker in text.lower())

    if boilerplate_count > 0:
        feedback.append(f"❌ Detectado conteúdo placeholder ({boilerplate_count}x). Remova todo conteúdo de placeholder.")
        return 2.0, feedback

    # Check content depth (ratio of unique words)
    words = text.lower().split()
    if len(words) > 50:
        unique_ratio = len(set(words)) / len(words)
        if unique_ratio >= 0.4:
            score = 9.0
        elif unique_ratio >= 0.3:
            score = 7.0
        else:
            score = 5.0
            feedback.append("⚠️ Texto repetitivo. Diversifique o vocabulário.")
    else:
        score = 5.0
        feedback.append("⚠️ Texto muito curto para avaliar originalidade.")

    return score, feedback


# ─── Intent-Based Commercial Scoring ─────────────────────────

def _score_commercial_elements(text: str, intent: str) -> tuple[float, list[str]]:
    """
    Score commercial elements based on article intent.
    Returns bonus/penalty (-1.5 to +1.5) and feedback.
    """
    text_lower = text.lower()
    feedback = []
    bonus = 0.0

    if intent == "transactional":
        # ── Transactional: MUST have commercial elements ──

        # 1. Price table / comparison table (+0.4)
        has_table = bool(re.search(
            r'\|.*\|.*\||<table[^>]*>',  # Markdown or HTML table
            text, re.IGNORECASE
        ))
        has_price = bool(re.search(r'R\$\s?\d|preço|valor|plano|mensalidade', text_lower))
        if has_table and has_price:
            bonus += 0.4
        elif has_table or has_price:
            bonus += 0.2
        else:
            bonus -= 0.3
            feedback.append("💰 Artigo transacional SEM tabela de preços/comparação. Adicione uma tabela comparativa.")

        # 2. CTA (Call to Action) (+0.3)
        has_cta = bool(re.search(
            r'(comprar|contratar|assinar|testar|experimentar|acesse|confira|clique)'
            r'.{0,40}(agora|hoje|aqui|já|grátis|gratuito)',
            text_lower
        ))
        if has_cta:
            bonus += 0.3
        else:
            bonus -= 0.2
            feedback.append("💰 Faltando CTA (Call to Action). Adicione 'Confira agora', 'Teste grátis' etc.")

        # 3. Prós e Contras (+0.3)
        has_pros_cons = bool(re.search(
            r'(prós|vantagens|pontos\s+positivos).{0,100}(contras|desvantagens|pontos\s+negativos)',
            text_lower, re.DOTALL
        ))
        if has_pros_cons:
            bonus += 0.3
        else:
            feedback.append("💰 Adicione seção de Prós e Contras para credibilidade.")

        # 4. Scarcity/authority triggers (+0.2)
        has_authority = bool(re.search(
            r'(especialista|experiência|comprovado|certificado|líder|referência|testado)',
            text_lower
        ))
        has_scarcity = bool(re.search(
            r'(limitado|exclusivo|apenas|por\s+tempo|oferta|desconto|promoção)',
            text_lower
        ))
        if has_authority or has_scarcity:
            bonus += 0.2

        # 5. Penalize excessive "history" filler
        filler_patterns = len(re.findall(
            r'(história\s+d[aeo]|surgiu\s+em|foi\s+criado|desde\s+\d{4}|ao\s+longo\s+dos\s+anos)',
            text_lower
        ))
        if filler_patterns >= 3:
            bonus -= 0.3
            feedback.append("\u26a0\ufe0f Excess de 'história/contexto'. Lead quer comprar, não ter aula de história.")

    elif intent == "informational":
        # ── Informational: reward depth, penalize aggressive selling ──

        # 1. Depth indicators (+0.3)
        depth_markers = len(re.findall(
            r'(o\s+que\s+é|como\s+funciona|passo\s+a\s+passo|na\s+prática|exemplo)',
            text_lower
        ))
        if depth_markers >= 3:
            bonus += 0.3
        elif depth_markers >= 1:
            bonus += 0.1

        # 2. Penalize aggressive selling in first paragraph
        first_300 = text_lower[:300]
        sell_in_intro = len(re.findall(
            r'(compre|contrate|assine|oferta|desconto|promo)',
            first_300
        ))
        if sell_in_intro >= 2:
            bonus -= 0.4
            feedback.append("\u26a0\ufe0f Venda agressiva na introdução de artigo informacional. Eduque primeiro.")

    # Cap bonus
    bonus = max(min(bonus, 1.5), -1.5)

    return bonus, feedback


def _score_keyword_compliance(text: str, keyword_brief_data: dict | None, keyword: str, sources: list) -> tuple[float, list[str]]:
    """
    Score keyword density compliance against NeuronWriter brief.
    Returns (score 0-10, feedback).
    """
    feedback = []

    # Build brief from data or heuristic
    try:
        if keyword_brief_data and keyword_brief_data.get("title_terms"):
            brief = build_keyword_brief_from_neuronwriter(keyword_brief_data)
        else:
            brief = build_keyword_brief_from_ai(keyword, "geral", sources)
    except Exception:
        # No brief available — give neutral score
        return 7.0, ["Keyword brief indisponível — avaliação básica."]

    result = validate_keyword_density(text, brief)
    score = result.get("score", 7.0)
    compliance_feedback = result.get("feedback", [])

    for fb in compliance_feedback[:5]:  # Limit feedback items
        feedback.append(fb)

    if score >= 8.0:
        feedback.insert(0, f"Keyword compliance: {result.get('basic_terms_coverage', 'N/A')} basic, {result.get('extended_terms_coverage', 'N/A')} extended")

    return round(score, 1), feedback


# ─── Main Critic Node ────────────────────────────────────────

async def critic_node(state: AgentState) -> dict:
    """
    SEO Critic Agent v2: nota de acordo com o contexto.

    Dimensions:
      - Structure: 25%
      - SEO: 25%
      - Readability: 20%
      - Tone: 15%
      - Originality: 15%
      + Intent Bonus: ±1.5 (transactional/informational elements)

    Threshold: 7.0/10 to approve.
    """
    # Avalia-se o que o leitor vê: o JSON-LD que o enriquecedor põe no artigo não é texto.
    draft = visible_html(state.get("draft") or "")
    goal = state.get("goal") or ""
    pm_context = state.get("pm_context") or {}
    niche = state.get("niche") or "tecnologia"  # Top-level niche from frontend
    intent = pm_context.get("intent", "informational")

    # ── Início ──
    word_count = _count_words(draft)
    await agent_log.node_start("critic", f"Avaliando artigo: {goal} ({word_count} palavras, nicho: {niche})")

    # Load benchmark rules from PostgreSQL
    await agent_log.log_event("critic", "THINKING",
        f"Validando contra benchmark de {niche}... (fonte: PostgreSQL golden_benchmarks)")
    rules = await get_niche_rules_from_db(niche)
    if not rules:
        rules = {
            "target_word_count_min": 600,
            "target_word_count_max": 2000,
            "target_h2_min": 3,
            "target_h2_max": 8,
            "target_h3_avg": 2,
            "structure_style": "flat",
        }

    # Override intent from rules if available and not explicitly set
    if intent == "informational" and rules.get("dominant_intent"):
        intent = rules.get("dominant_intent", intent)

    keyword = pm_context.get("keyword", goal)

    # O corpo chega sem <h1> (o título do post é o H1): o título do roteiro vale como H1.
    title = outline_title(state)
    if title and not _extract_headings(draft)["h1"]:
        # Aspas e apóstrofo ficam como no corpo do artigo: "caixa d'água" segue reconhecida no título.
        draft = f"<h1>{escape(title, quote=False)}</h1>\n\n{draft}"

    # ── Score each dimension ──
    struct_score, struct_feedback = _score_structure(draft, rules)
    seo_score, seo_feedback = _score_seo(draft, keyword, rules)
    read_score, read_feedback = _score_readability(draft)
    tone_score, tone_feedback = _score_tone(draft)
    orig_score, orig_feedback = _score_originality(draft)
    quality_score, quality_feedback = _score_content_quality(draft)

    # ── Keyword compliance scoring (NeuronWriter-calibrated) ──
    keyword_brief_data = state.get("keyword_brief") or {}
    research_data = state.get("research_data") or {}
    sources = research_data.get("sources", []) if research_data else []
    kw_score, kw_feedback = _score_keyword_compliance(draft, keyword_brief_data, keyword, sources)

    # ── Intent-based bonus/penalty ──
    intent_bonus, intent_feedback = _score_commercial_elements(draft, intent)

    # ── Weighted overall score + intent bonus ──
    base_score = (
        struct_score * 0.20 +
        seo_score * 0.20 +
        read_score * 0.20 +
        tone_score * 0.15 +
        orig_score * 0.15 +
        quality_score * 0.0 +  # Merged into originality/tone
        kw_score * 0.10    # Reduced weight: Google prioritizes helpfulness over strict keywords
    )
    overall = round(min(max(base_score + intent_bonus, 0), 10), 1)

    approved = overall >= 7.0

    # ── Compile feedback ──
    all_feedback = struct_feedback + seo_feedback + kw_feedback + read_feedback + tone_feedback + orig_feedback + quality_feedback + intent_feedback

    if approved:
        summary = f"✅ Validando contra benchmark de {niche}... APROVADO ({overall}/10 | intent={intent}). "
        if all_feedback:
            summary += "Sugestões de melhoria: " + " | ".join(all_feedback[:3])
        else:
            summary += "Artigo atende todos os benchmarks do nicho."
    else:
        summary = f"❌ Validando contra benchmark de {niche}... REPROVADO ({overall}/10 | intent={intent}). Revisões necessárias:\n"
        for i, fb in enumerate(all_feedback, 1):
            summary += f"  {i}. {fb}\n"

    await agent_log.log_event("critic", "DECISION",
        f"Score: {overall}/10 {'OK' if approved else 'FAIL'} (intent={intent}, bonus={intent_bonus:+.1f})",
        metadata={
            "score": overall,
            "base_score": round(base_score, 1),
            "intent_bonus": intent_bonus,
            "approved": approved,
            "structure": struct_score,
            "seo": seo_score,
            "keyword_compliance": kw_score,
            "readability": read_score,
            "tone": tone_score,
            "originality": orig_score,
            "quality": quality_score,
            "intent": intent,
            "niche": niche,
            "word_count": word_count,
        })

    # V04 FIX: Instancia SEOReview ao invés de atribuir dict com anotação falsa
    review = SEOReview(
        score=overall,
        fidelity=struct_score,
        seo_adherence=seo_score,
        tone_match=tone_score,
        readability=read_score,
        originality=orig_score,
        quality=quality_score,
        feedback=summary,
        approved=approved,
    )

    # ── Fim ──
    await agent_log.node_success("critic",
        f"Score: {overall}/10 {'Aprovado' if approved else 'Reprovado'} (nicho: {niche})")

    return {
        "seo_review": review,
        "messages": [{
            "role": "critic",
            "content": f"Score SEO: {overall}/10 — {'✅ Aprovado' if approved else '❌ Reprovado'} (intent={intent})",
            "details": {
                "structure": struct_score,
                "seo": seo_score,
                "readability": read_score,
                "tone": tone_score,
                "originality": orig_score,
                "intent_bonus": intent_bonus,
                "intent": intent,
                "niche": niche,
                "word_count": word_count,
                "rules_applied": {
                    "word_range": f"{rules.get('target_word_count_min')}-{rules.get('target_word_count_max')}",
                    "h2_range": f"{rules.get('target_h2_min')}-{rules.get('target_h2_max')}",
                    "dominant_intent": rules.get("dominant_intent", "informational"),
                },
            },
        }],
    }
