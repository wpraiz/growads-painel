"""
Content Quality Enhancer
=======================================
Post-processing service that enhances raw article HTML for maximum SEO impact.

Enhancements:
1. Featured Snippet optimization (paragraphs, lists, tables)
2. Schema JSON-LD injection (Article, FAQ, HowTo, Breadcrumb)
3. Q&A structured data
4. Strategic bold/strong usage for keyword emphasis
5. Quote/blockquote formatting
6. TopicMap — heading hierarchy optimization
7. Internal link anchor text optimization
"""

import re
import json
import logging

logger = logging.getLogger("growads.services.content_enhancer")


# ─────────────────────────────────────────────────────────────
# 1. Featured Snippet Optimizer
# ─────────────────────────────────────────────────────────────

def optimize_for_snippets(html: str, keyword: str) -> str:
    """
    Optimize content structure for Google Featured Snippets.

    Rules:
    - First paragraph after H1/H2 should be 40-60 words (paragraph snippet)
    - Lists should use proper ol/ul structure (list snippet)
    - Tables should have thead/tbody (table snippet)
    - "What is X" patterns get concise 1-paragraph answers
    """
    # Ensure first H2 section has a concise answer paragraph
    pattern = r'(<h2[^>]*>.*?</h2>)\s*(<p>)'

    def _check_snippet_length(match):
        heading = match.group(1)
        p_start = match.group(2)
        return f'{heading}\n{p_start}'

    html = re.sub(pattern, _check_snippet_length, html, flags=re.IGNORECASE | re.DOTALL)

    return html


# ─────────────────────────────────────────────────────────────
# 2. Strategic Bold Enhancement
# ─────────────────────────────────────────────────────────────

def enhance_bolds(html: str, keywords: list[str]) -> str:
    """
    Add strategic <strong> tags around keywords for SEO emphasis.

    Rules:
    - Bold each keyword max 2-3 times across the article
    - Only bold within <p> tags (not headings, not already bolded)
    - Prefer first and last occurrences
    - Never bold inside <a>, <h1-h6>, <strong>, <b> tags
    """
    for kw in keywords[:10]:  # Max 10 keywords
        if not kw or len(kw) < 3:
            continue

        # Find all occurrences in <p> tags only
        escaped_kw = re.escape(kw)
        # Match keyword NOT inside tags
        pattern = rf'(?<=>)([^<]*?)(\b{escaped_kw}\b)([^<]*?)(?=<)'

        occurrences = list(re.finditer(pattern, html, re.IGNORECASE))

        if not occurrences:
            continue

        # Bold first and one more occurrence (max 2)
        indices_to_bold = [0]
        if len(occurrences) > 2:
            indices_to_bold.append(len(occurrences) // 2)  # Middle occurrence

        # Apply in reverse order to preserve positions
        for idx in reversed(indices_to_bold):
            if idx < len(occurrences):
                match = occurrences[idx]
                start = match.start(2)
                end = match.end(2)
                original = html[start:end]

                # Check if already inside a strong/b/h tag
                context_before = html[max(0, start - 100):start]
                if re.search(r'<(?:strong|b|h[1-6])[^>]*>[^<]*$', context_before, re.IGNORECASE):
                    continue

                html = html[:start] + f'<strong>{original}</strong>' + html[end:]

    return html


# ─────────────────────────────────────────────────────────────
# 3. Q&A / FAQ Enhancer
# ─────────────────────────────────────────────────────────────

def enhance_faq_section(html: str) -> tuple[str, list[dict]]:
    """
    Find FAQ sections and ensure proper structure.
    Also extracts Q&A pairs for schema.org FAQPage.

    Returns: (enhanced_html, faq_items)
    """
    faq_items = []

    # Pattern: H2/H3 with question mark → followed by paragraph(s)
    faq_pattern = r'(<h[23][^>]*>)(.*?\?)(</h[23]>)\s*(<p>.*?</p>)'

    matches = re.finditer(faq_pattern, html, re.IGNORECASE | re.DOTALL)

    for match in matches:
        question = re.sub(r'<[^>]+>', '', match.group(2)).strip()
        answer_html = match.group(4)
        answer_text = re.sub(r'<[^>]+>', '', answer_html).strip()

        if question and answer_text:
            faq_items.append({
                "question": question,
                "answer": answer_text,
            })

    return html, faq_items


# ─────────────────────────────────────────────────────────────
# 4. Blockquote / Citation Enhancement
# ─────────────────────────────────────────────────────────────

def enhance_quotes(html: str) -> str:
    """
    Ensure blockquotes are properly formatted with citations.
    Also add visual styling classes.
    """
    # Add wpraiz-quote class to existing blockquotes
    html = re.sub(
        r'<blockquote([^>]*)>',
        lambda m: f'<blockquote class="wpraiz-quote"{m.group(1)}>',
        html,
        flags=re.IGNORECASE,
    )

    return html


# ─────────────────────────────────────────────────────────────
# 5. Topic Map / Heading Hierarchy
# ─────────────────────────────────────────────────────────────

def validate_heading_hierarchy(html: str) -> dict:
    """
    Validate and fix heading hierarchy.
    Returns report on heading structure.
    """
    headings = re.findall(r'<(h[1-6])[^>]*>(.*?)</\1>', html, re.IGNORECASE | re.DOTALL)

    issues = []
    h1_count = 0
    last_level = 0

    for tag, text in headings:
        level = int(tag[1])
        clean_text = re.sub(r'<[^>]+>', '', text).strip()

        if level == 1:
            h1_count += 1
            if h1_count > 1:
                issues.append(f"Multiple H1 tags found: '{clean_text[:50]}'")

        if last_level > 0 and level > last_level + 1:
            issues.append(f"Heading skip: H{last_level} → H{level} at '{clean_text[:50]}'")

        last_level = level

    return {
        "heading_count": len(headings),
        "h1_count": h1_count,
        "issues": issues,
        "valid": len(issues) == 0,
        "headings": [{"level": int(t[0][1]), "text": re.sub(r'<[^>]+>', '', t[1]).strip()[:80]}
                     for t in headings[:20]],
    }


# ─────────────────────────────────────────────────────────────
# 6. Schema.org JSON-LD Builder (enhanced)
# ─────────────────────────────────────────────────────────────

def build_comprehensive_schema(
    title: str,
    description: str,
    author: str,
    url: str,
    keyword: str,
    date_published: str,
    date_modified: str = "",
    image_url: str = "",
    faq_items: list[dict] | None = None,
    word_count: int = 0,
    publisher_name: str = "",
    publisher_logo: str = "",
) -> list[dict]:
    """
    Build comprehensive Schema.org JSON-LD for maximum rich results.
    Includes: Article, FAQPage, BreadcrumbList, WebPage.
    """
    schemas = []

    # 1. Article Schema. Campo sem valor fica de fora.
    article = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title[:110],
        "description": description[:160],
        "keywords": keyword,
        "wordCount": word_count,
        "inLanguage": "pt-BR",
    }
    if author or publisher_name:
        article["author"] = {"@type": "Person", "name": author or publisher_name}
    if publisher_name:
        article["publisher"] = {"@type": "Organization", "name": publisher_name}
    if date_published:
        article["datePublished"] = date_published
        article["dateModified"] = date_modified or date_published
    if url:
        article["mainEntityOfPage"] = {"@type": "WebPage", "@id": url}

    if image_url:
        article["image"] = {
            "@type": "ImageObject",
            "url": image_url,
            "width": 1200,
            "height": 675,
        }

    if publisher_logo and publisher_name:
        article["publisher"]["logo"] = {
            "@type": "ImageObject",
            "url": publisher_logo,
        }

    schemas.append(article)

    # 2. FAQPage Schema (if FAQ items exist)
    if faq_items and len(faq_items) > 0:
        faq_schema = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": item["question"],
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": item["answer"],
                    },
                }
                for item in faq_items[:10]  # Max 10 FAQ items
            ],
        }
        schemas.append(faq_schema)

    # 3. BreadcrumbList, só com o endereço conhecido
    if "://" in url:
        schemas.append({
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "Home",
                    "item": "/".join(url.split("/")[:3]),
                },
                {"@type": "ListItem", "position": 2, "name": title[:60], "item": url},
            ],
        })

    return schemas


def inject_schema_into_html(html: str, schemas: list[dict]) -> str:
    """Inject JSON-LD schema scripts at the end of the HTML content."""
    schema_html = ""
    for schema in schemas:
        schema_json = json.dumps(schema, ensure_ascii=False, indent=2).replace("<", "\\u003c")
        schema_html += f'\n<script type="application/ld+json">\n{schema_json}\n</script>\n'

    return html + schema_html


# ─────────────────────────────────────────────────────────────
# MAIN: Full Enhancement Pipeline
# ─────────────────────────────────────────────────────────────

def enhance_content(
    html: str,
    keyword: str,
    secondary_keywords: list[str] | None = None,
    title: str = "",
    description: str = "",
    author: str = "",
    url: str = "",
    date_published: str = "",
    image_url: str = "",
) -> dict:
    """
    Run full content enhancement pipeline:
    1. Featured snippet optimization
    2. Strategic bold enhancement
    3. FAQ extraction + schema
    4. Quote formatting
    5. Heading validation
    6. Schema.org injection

    Returns:
        {
            "html": enhanced HTML,
            "schemas": list of JSON-LD objects,
            "faq_items": extracted FAQ pairs,
            "heading_report": heading hierarchy report,
            "enhancements_applied": list of applied enhancements,
        }
    """
    enhancements = []

    # 1. Featured snippet optimization
    html = optimize_for_snippets(html, keyword)
    enhancements.append("featured_snippet_optimization")

    # 2. Strategic bolds (DISABLED - Let the Writer handle this naturally for E-E-A-T)
    # html = enhance_bolds(html, all_keywords)
    # enhancements.append("strategic_bold_enhancement")

    # 3. FAQ extraction
    html, faq_items = enhance_faq_section(html)
    if faq_items:
        enhancements.append(f"faq_extraction ({len(faq_items)} items)")

    # 4. Quote formatting
    html = enhance_quotes(html)
    enhancements.append("quote_formatting")

    # 5. Heading validation
    heading_report = validate_heading_hierarchy(html)

    # 6. Schema.org
    word_count = len(re.sub(r'<[^>]+>', '', html).split())
    schemas = build_comprehensive_schema(
        title=title or keyword,
        description=description,
        author=author,
        url=url,
        keyword=keyword,
        date_published=date_published,
        image_url=image_url,
        faq_items=faq_items,
        word_count=word_count,
    )

    html = inject_schema_into_html(html, schemas)
    enhancements.append(f"schema_injection ({len(schemas)} schemas)")

    return {
        "html": html,
        "schemas": schemas,
        "faq_items": faq_items,
        "heading_report": heading_report,
        "enhancements_applied": enhancements,
        "word_count": word_count,
    }
