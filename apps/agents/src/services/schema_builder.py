"""
Schema.org JSON-LD Builder
=====================================
Generates structured data for rich results in Google SERPs.
Follows https://schema.org/docs/schemas.html specs.
"""

import json
import re
from datetime import datetime, timezone


def build_article_schema(
    title: str,
    author_name: str = "",
    date_published: str | None = None,
    date_modified: str | None = None,
    url: str = "",
    image_url: str = "",
    description: str = "",
    publisher_name: str = "",
    publisher_logo: str = "",
    word_count: int = 0,
    keywords: list[str] | None = None,
) -> dict:
    """
    Build Article/BlogPosting schema.org JSON-LD.
    https://schema.org/Article
    """
    now = datetime.now(timezone.utc).isoformat()
    schema = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title[:110],  # Google limit
        "name": title,
        "description": description[:200] if description else "",
        "datePublished": date_published or now,
        "dateModified": date_modified or date_published or now,
        "mainEntityOfPage": {
            "@type": "WebPage",
            "@id": url,
        },
    }

    if author_name:
        schema["author"] = {"@type": "Person", "name": author_name}
    if publisher_name:
        schema["publisher"] = {"@type": "Organization", "name": publisher_name}
        if publisher_logo:
            schema["publisher"]["logo"] = {"@type": "ImageObject", "url": publisher_logo}
    if not url:
        schema.pop("mainEntityOfPage", None)

    if image_url:
        schema["image"] = {
            "@type": "ImageObject",
            "url": image_url,
            "width": 1200,
            "height": 675,  # 16:9
        }

    if word_count:
        schema["wordCount"] = word_count

    if keywords:
        schema["keywords"] = ", ".join(keywords[:10])

    return schema


def build_faq_schema(qa_pairs: list[dict]) -> dict | None:
    """
    Build FAQPage schema.org JSON-LD.
    https://schema.org/FAQPage

    qa_pairs: [{"question": "...", "answer": "..."}, ...]
    """
    if not qa_pairs:
        return None

    entities = []
    for qa in qa_pairs[:10]:  # Google supports up to ~10
        q = qa.get("question", "").strip()
        a = qa.get("answer", "").strip()
        if q and a:
            entities.append({
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": a,
                },
            })

    if not entities:
        return None

    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": entities,
    }


def build_howto_schema(
    name: str,
    description: str,
    steps: list[dict],
    total_time: str = "PT30M",
    image_url: str = "",
) -> dict | None:
    """
    Build HowTo schema.org JSON-LD.
    https://schema.org/HowTo

    steps: [{"name": "Step 1 title", "text": "Step 1 description"}, ...]
    """
    if not steps:
        return None

    schema_steps = []
    for i, step in enumerate(steps):
        schema_steps.append({
            "@type": "HowToStep",
            "position": i + 1,
            "name": step.get("name", f"Passo {i + 1}"),
            "text": step.get("text", ""),
        })

    schema = {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": name,
        "description": description,
        "totalTime": total_time,
        "step": schema_steps,
    }

    if image_url:
        schema["image"] = image_url

    return schema


def build_breadcrumb_schema(
    site_name: str = "",
    site_url: str = "",
    category: str = "",
    article_title: str = "",
    article_url: str = "",
) -> dict:
    """
    Build BreadcrumbList schema.org JSON-LD.
    https://schema.org/BreadcrumbList
    """
    items = [
        {
            "@type": "ListItem",
            "position": 1,
            "name": site_name,
            "item": site_url,
        }
    ]

    if category:
        items.append({
            "@type": "ListItem",
            "position": 2,
            "name": category,
            "item": f"{site_url}/categoria/{_slugify(category)}",
        })

    if article_title:
        items.append({
            "@type": "ListItem",
            "position": len(items) + 1,
            "name": article_title[:60],
            "item": article_url or f"{site_url}/{_slugify(article_title)}",
        })

    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": items,
    }


def extract_faq_from_html(html: str) -> list[dict]:
    """
    Extract FAQ Q&A pairs from HTML content.
    Looks for H3 headers that are questions (end with ?) and their following content.
    Strictly H3 to avoid capturing main H2 sections as FAQ items.
    """
    qa_pairs = []

    # Find question headers (Strictly H3 ending with ?)
    pattern = r'<h3[^>]*>(.*?)</h3>(.*?)(?=<h[23]|$)'
    matches = re.findall(pattern, html, re.S | re.I)

    for heading, content in matches:
        heading_clean = re.sub(r'<[^>]+>', '', heading).strip()
        if heading_clean.endswith("?") or any(
            heading_clean.lower().startswith(q)
            for q in ["como ", "o que ", "qual ", "quais ", "por que ", "quando ", "onde ", "quanto "]
        ):
            # Extract first paragraph as answer
            answer_match = re.search(r'<p>(.*?)</p>', content, re.S)
            if answer_match:
                answer = re.sub(r'<[^>]+>', '', answer_match.group(1)).strip()
                if len(answer) > 20:
                    qa_pairs.append({
                        "question": heading_clean,
                        "answer": answer[:500],
                    })

    return qa_pairs


def extract_howto_steps_from_html(html: str) -> list[dict]:
    """
    Extract HowTo steps from HTML content.
    Looks for H3 headers with "Passo", "Step", numbered patterns.
    """
    steps = []
    pattern = r'<h3[^>]*>(.*?)</h3>\s*<p>(.*?)</p>'
    matches = re.findall(pattern, html, re.S | re.I)

    for heading, content in matches:
        heading_clean = re.sub(r'<[^>]+>', '', heading).strip()
        content_clean = re.sub(r'<[^>]+>', '', content).strip()
        # Check if heading looks like a step
        if (
            re.match(r'^\d+[\.\):]', heading_clean)
            or any(w in heading_clean.lower() for w in ["passo", "step", "etapa"])
        ):
            steps.append({
                "name": heading_clean,
                "text": content_clean[:300],
            })

    return steps


def inject_schemas_into_html(html: str, schemas: list[dict]) -> str:
    """
    Append schema.org JSON-LD script tags to HTML content.
    """
    if not schemas:
        return html

    schema_scripts = []
    for schema in schemas:
        if schema:
            json_str = json.dumps(schema, ensure_ascii=False, indent=2).replace("<", "\\u003c")
            schema_scripts.append(
                f'<script type="application/ld+json">\n{json_str}\n</script>'
            )

    return html + "\n\n" + "\n".join(schema_scripts)


def _slugify(text: str) -> str:
    """Simple slugify for URLs."""
    text = text.lower().strip()
    text = re.sub(r'[áàâãä]', 'a', text)
    text = re.sub(r'[éèêë]', 'e', text)
    text = re.sub(r'[íìîï]', 'i', text)
    text = re.sub(r'[óòôõö]', 'o', text)
    text = re.sub(r'[úùûü]', 'u', text)
    text = re.sub(r'[ç]', 'c', text)
    text = re.sub(r'[ñ]', 'n', text)
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'[\s]+', '-', text)
    return text[:80]
