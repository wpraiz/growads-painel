"""
Nó de SEO
============================
Post-processes Writer output with:
- Schema.org JSON-LD injection (Article, FAQ, HowTo, Breadcrumb)
- Meta title/description optimization
- Focus keyword bold enhancement
- Internal link validation
- FAQ extraction from content

Runs AFTER Writer, BEFORE Critic in the pipeline.
"""

import re
from urllib.parse import urlsplit
import logging

from state import AgentState, outline_title
from core.logs import agent_log
from services.schema_builder import (
    build_article_schema,
    build_faq_schema,
    build_howto_schema,
    build_breadcrumb_schema,
    extract_faq_from_html,
    extract_howto_steps_from_html,
)
from services.meta_optimizer import (
    optimize_meta_title,
    optimize_meta_description,
    generate_seo_slug,
    build_seo_fields,
)
from services.content_enhancer import enhance_content

logger = logging.getLogger("growads.seo_enricher")


def _extract_h1(html: str) -> str:
    """Extract H1 text from HTML."""
    match = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.I | re.S)
    if match:
        return re.sub(r'<[^>]+>', '', match.group(1)).strip()
    return ""


def _extract_blockquote_meta(html: str) -> str:
    """Extract first blockquote as meta description candidate."""
    match = re.search(r'<blockquote[^>]*>(.*?)</blockquote>', html, re.I | re.S)
    if match:
        return re.sub(r'<[^>]+>', '', match.group(1)).strip()
    return ""


def _extract_first_paragraph(html: str) -> str:
    """Extract first paragraph text."""
    match = re.search(r'<p>(.*?)</p>', html, re.I | re.S)
    if match:
        return re.sub(r'<[^>]+>', '', match.group(1)).strip()
    return ""


def _bold_first_keyword_occurrence(html: str, keyword: str) -> str:
    """
    Bold the first occurrence of the focus keyword in each H2 section body.
    Only bolds in <p> tags, not in headers.
    """
    if not keyword:
        return html

    keyword_lower = keyword.lower()

    # Find all <p> tags and bold the first keyword occurrence in each H2 section
    def bold_in_paragraph(match):
        p_content = match.group(1)
        p_lower = p_content.lower()

        idx = p_lower.find(keyword_lower)
        if idx >= 0:
            # Check if already inside a <strong> tag
            before = p_content[:idx]
            if '<strong>' not in before[-20:]:
                original_text = p_content[idx:idx + len(keyword)]
                bolded = f"<strong>{original_text}</strong>"
                return f"<p>{p_content[:idx]}{bolded}{p_content[idx + len(keyword):]}</p>"

        return match.group(0)

    # Only bold first occurrence globally
    result = re.sub(r'<p>(.*?)</p>', bold_in_paragraph, html, count=3, flags=re.S | re.I)
    return result


def _replace_placeholder_links(html: str, site_links: list[dict]) -> str:
    """Replace href='#' placeholder links with real internal URLs."""
    if not site_links:
        return html

    # Find all href="#" links
    placeholder_pattern = r'<a[^>]*href=["\']#["\'][^>]*>(.*?)</a>'
    matches = list(re.finditer(placeholder_pattern, html, re.I | re.S))

    if not matches:
        return html

    result = html
    for i, match in enumerate(matches):
        if i < len(site_links):
            link = site_links[i]
            anchor_text = match.group(1)
            url = link.get("url", "#") if isinstance(link, dict) else getattr(link, "url", "#")
            title = link.get("title", "") if isinstance(link, dict) else getattr(link, "title", "")
            replacement = f'<a href="{url}" title="{title}">{anchor_text}</a>'
            result = result.replace(match.group(0), replacement, 1)

    return result


async def seo_enricher_node(state: AgentState) -> dict:
    """
    SEO Enricher — post-processes Writer draft with structured data and meta optimization.

    Pipeline:
    1. Extract title, meta description from draft
    2. Build schema.org JSON-LD (Article + FAQ + HowTo + Breadcrumb)
    3. Optimize meta title + description for CTR
    4. Bold keyword enhancement
    5. Replace placeholder internal links
    6. Inject schema scripts into HTML
    """
    draft = state.get("draft", "")
    goal = state.get("goal", "")
    niche = state.get("niche", "tecnologia")
    brand_profile = state.get("brand_profile", None)

    if not draft:
        return {"current_phase": "reviewing"}

    await agent_log.node_start("seo_enricher", f"Enriquecendo SEO: {goal}")

    # ─── Step 1: Extract base data ───────────────────────────
    # O corpo chega sem <h1>: o título do artigo é o do roteiro.
    h1_title = _extract_h1(draft) or outline_title(state)
    blockquote_meta = _extract_blockquote_meta(draft)
    first_para = _extract_first_paragraph(draft)
    word_count = len(re.sub(r'<[^>]+>', ' ', draft).split())

    # Marca e endereço são os da pessoa; sem eles os campos ficam fora do schema.
    brand_name = (brand_profile.get("brand_name", "") if brand_profile else "") or ""
    author_name = brand_name
    wp_url = (state.get("wp_url") or "").rstrip("/")

    await agent_log.log_event("seo_enricher", "THINKING",
        f"Extracted: H1='{h1_title[:50]}', meta={len(blockquote_meta)} chars, {word_count} palavras")

    # ─── Step 2: Optimize Meta ───────────────────────────────
    meta_title = optimize_meta_title(h1_title or goal, goal, brand_name)
    meta_desc = optimize_meta_description(
        blockquote_meta or first_para or h1_title,
        goal,
    )
    slug = generate_seo_slug(h1_title or goal, goal)

    seo_meta = build_seo_fields(meta_title, meta_desc, goal, slug)

    await agent_log.log_event("seo_enricher", "DECISION",
        f"Meta title: '{meta_title}' ({len(meta_title)} chars) | "
        f"Meta desc: {len(meta_desc)} chars | Slug: {slug}")

    # ─── Step 3: Extract FAQ + HowTo ────────────────────────
    faq_pairs = extract_faq_from_html(draft)
    howto_steps = extract_howto_steps_from_html(draft)

    await agent_log.log_event("seo_enricher", "DECISION",
        f"Extracted {len(faq_pairs)} FAQ pairs, {len(howto_steps)} HowTo steps")

    # ─── Step 4: Build Schema.org JSON-LD ────────────────────
    schemas = []

    # Article schema (always)
    article_url = f"{wp_url}/{slug}" if wp_url else ""
    schemas.append(build_article_schema(
        title=h1_title or goal,
        author_name=author_name,
        url=article_url,
        description=meta_desc,
        publisher_name=brand_name,
        word_count=word_count,
        keywords=goal.split()[:5],
    ))

    # FAQ schema (if questions found)
    if faq_pairs:
        faq_schema = build_faq_schema(faq_pairs)
        if faq_schema:
            schemas.append(faq_schema)

    # HowTo schema (if steps found)
    if howto_steps:
        howto_schema = build_howto_schema(
            name=h1_title or goal,
            description=meta_desc,
            steps=howto_steps,
        )
        if howto_schema:
            schemas.append(howto_schema)

    # Breadcrumb só com o site conhecido
    if wp_url:
        schemas.append(build_breadcrumb_schema(
            site_name=brand_name or urlsplit(wp_url).hostname or "",
            site_url=wp_url,
            category=niche.replace("_", " ").title(),
            article_title=h1_title or goal,
            article_url=article_url,
        ))

    # ─── Step 5: Run Content Enhancer (snippets, bolds, quotes) ─
    keyword_brief = state.get("keyword_brief", {}) or {}
    # title_terms pode ser list[str] ou list[dict] — tratar ambos
    title_terms_raw = keyword_brief.get("title_terms", [])[:8]
    secondary_kws = [
        t if isinstance(t, str) else t.get("term", "") if isinstance(t, dict) else str(t)
        for t in title_terms_raw
    ]

    # V04 FIX: era `enriched` (NameError) — variável correta é `draft`
    enhanced_result = enhance_content(
        html=draft,
        keyword=goal,
        secondary_keywords=secondary_kws,
        title=h1_title or goal,
        description=meta_desc,
        author=author_name,
        # O endereço do post só existe depois da publicação (o painel propõe o slug pelo título e a
        # pessoa pode trocar): o JSON-LD que vai no artigo não afirma um endereço previsto.
        url="",
        date_published="",
        image_url="",
    )

    enriched = enhanced_result.get("html", draft)
    heading_report = enhanced_result.get("heading_report", {})

    # Merge FAQ items from enhancer if we got more
    enhancer_faqs = enhanced_result.get("faq_items", [])
    if enhancer_faqs and len(enhancer_faqs) > len(faq_pairs):
        faq_pairs = enhancer_faqs

    enhancements = enhanced_result.get("enhancements_applied", [])

    await agent_log.log_event("seo_enricher", "DECISION",
        f"Content enhanced: {', '.join(enhancements)}. "
        f"Headings: {'valid' if heading_report.get('valid') else 'issues found'}")
    # ─── Log: SUCCESS ───────────────────────────────────────
    await agent_log.node_success("seo_enricher",
        f"SEO enriched: {len(schemas)} schemas, meta optimized, "
        f"{'FAQ(' + str(len(faq_pairs)) + ')' if faq_pairs else 'no-FAQ'}")

    return {
        "draft": enriched,
        "seo_meta": seo_meta,
        "schema_json_ld": schemas,
        "current_phase": "reviewing",
        "messages": [{
            "role": "seo_enricher",
            "content": (
                f"SEO enriched: {len(schemas)} schema.org blocks, "
                f"meta title ({len(meta_title)} chars), "
                f"meta desc ({len(meta_desc)} chars), "
                f"{len(faq_pairs)} FAQ pairs, {len(howto_steps)} HowTo steps."
            ),
        }],
    }
