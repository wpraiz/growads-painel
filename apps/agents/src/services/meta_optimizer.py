"""
Meta Title/Description Optimizer
===========================================
Optimizes meta tags for CTR following Google/Bing best practices.
Handles SEO plugin field mapping (Yoast, RankMath, AIOSEO).
"""

import re


def optimize_meta_title(
    raw_title: str,
    focus_keyword: str,
    brand_name: str = "",
    max_chars: int = 60,
) -> str:
    """
    Optimize meta title for SEO + CTR.
    Rules:
    - Max 60 chars (Google truncates at ~55-60)
    - Focus keyword as close to start as possible
    - Include brand if space allows
    - Use power words for CTR
    """
    # Strip HTML
    title = re.sub(r'<[^>]+>', '', raw_title).strip()

    # If already within limits and contains keyword, just clean up
    if len(title) <= max_chars and focus_keyword.lower() in title.lower():
        return title

    # If too long, try to shorten while keeping keyword
    if len(title) > max_chars:
        # Try to cut at a natural break point
        truncated = title[:max_chars]
        # Find last space before limit
        last_space = truncated.rfind(' ')
        if last_space > max_chars * 0.6:
            truncated = truncated[:last_space]

        # Ensure focus keyword is still present
        if focus_keyword.lower() in truncated.lower():
            return truncated
        else:
            # Keyword was cut — rebuild with keyword first
            kw_len = len(focus_keyword)
            remaining = max_chars - kw_len - 3  # " - " separator
            if remaining > 15:
                suffix = title[:remaining].strip()
                return f"{focus_keyword} - {suffix}"
            return focus_keyword[:max_chars]

    return title


def optimize_meta_description(
    content_summary: str,
    focus_keyword: str,
    max_chars: int = 160,
) -> str:
    """
    Optimize meta description for CTR.
    Rules:
    - 150-160 chars
    - Contains focus keyword (bolded in SERP)
    - Ends with CTA or value proposition
    - No truncation mid-sentence
    """
    # Strip HTML
    desc = re.sub(r'<[^>]+>', '', content_summary).strip()

    # If too short, pad with CTA
    if len(desc) < 100:
        cta = f" Descubra tudo sobre {focus_keyword} e comece hoje mesmo!"
        desc = desc.rstrip('.') + '.' + cta

    # If too long, truncate at sentence boundary
    if len(desc) > max_chars:
        # Try to end at a period
        truncated = desc[:max_chars]
        last_period = truncated.rfind('.')
        last_excl = truncated.rfind('!')
        best_end = max(last_period, last_excl)

        if best_end > max_chars * 0.6:
            desc = truncated[:best_end + 1]
        else:
            # End at word boundary
            last_space = truncated.rfind(' ')
            if last_space > max_chars * 0.7:
                desc = truncated[:last_space] + "..."
            else:
                desc = truncated[:max_chars - 3] + "..."

    # Ensure focus keyword is present
    if focus_keyword.lower() not in desc.lower():
        # Prepend keyword context
        prefix = f"{focus_keyword}: "
        if len(prefix) + len(desc) <= max_chars:
            desc = prefix + desc[0].lower() + desc[1:]
        else:
            # Replace first sentence
            available = max_chars - len(prefix)
            desc = prefix + desc[:available]

    return desc


def generate_seo_slug(title: str, focus_keyword: str = "") -> str:
    """
    Generate clean URL slug.
    Rules:
    - Use focus keyword if provided
    - Max 60 chars
    - Only lowercase, numbers, hyphens
    - No stop words
    """
    base = focus_keyword if focus_keyword else title

    slug = base.lower().strip()

    # Transliterate accented characters
    replacements = {
        'á': 'a', 'à': 'a', 'â': 'a', 'ã': 'a', 'ä': 'a',
        'é': 'e', 'è': 'e', 'ê': 'e', 'ë': 'e',
        'í': 'i', 'ì': 'i', 'î': 'i', 'ï': 'i',
        'ó': 'o', 'ò': 'o', 'ô': 'o', 'õ': 'o', 'ö': 'o',
        'ú': 'u', 'ù': 'u', 'û': 'u', 'ü': 'u',
        'ç': 'c', 'ñ': 'n',
    }
    for old, new in replacements.items():
        slug = slug.replace(old, new)

    # Remove non-alpha-numeric
    slug = re.sub(r'[^a-z0-9\s-]', '', slug)

    # Remove stop words
    stop_words = {'de', 'do', 'da', 'dos', 'das', 'em', 'no', 'na', 'nos', 'nas',
                  'um', 'uma', 'para', 'por', 'com', 'sem', 'que', 'se', 'ou', 'ao',
                  'the', 'a', 'an', 'is', 'in', 'on', 'at', 'to', 'for', 'of'}
    words = [w for w in slug.split() if w not in stop_words]
    slug = '-'.join(words)

    return slug[:60]


def build_seo_fields(
    meta_title: str,
    meta_description: str,
    focus_keyword: str,
    slug: str,
    seo_plugin: str = "yoast",
) -> dict:
    """
    Build SEO fields dict compatible with the detected WP SEO plugin.

    Supported plugins:
    - yoast (Yoast SEO)
    - rankmath (Rank Math)
    - aioseo (All in One SEO)

    Returns dict with the correct meta key names for WP REST API.
    """
    base = {
        "meta_title": meta_title,
        "meta_description": meta_description,
        "focus_keyword": focus_keyword,
        "slug": slug,
    }

    if seo_plugin == "yoast":
        base["wp_meta"] = {
            "_yoast_wpseo_title": meta_title,
            "_yoast_wpseo_metadesc": meta_description,
            "_yoast_wpseo_focuskw": focus_keyword,
        }
    elif seo_plugin == "rankmath":
        base["wp_meta"] = {
            "rank_math_title": meta_title,
            "rank_math_description": meta_description,
            "rank_math_focus_keyword": focus_keyword,
        }
    elif seo_plugin == "aioseo":
        base["wp_meta"] = {
            "_aioseo_title": meta_title,
            "_aioseo_description": meta_description,
            "_aioseo_keywords": focus_keyword,
        }
    else:
        # Generic — set all for maximum compatibility
        base["wp_meta"] = {
            "_yoast_wpseo_title": meta_title,
            "_yoast_wpseo_metadesc": meta_description,
            "_yoast_wpseo_focuskw": focus_keyword,
            "rank_math_title": meta_title,
            "rank_math_description": meta_description,
            "rank_math_focus_keyword": focus_keyword,
        }

    return base
