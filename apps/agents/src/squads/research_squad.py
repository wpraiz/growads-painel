"""
Research Squad
=========================
Specialized agents for pre-writing research:
- SERP Analyzer: Deep analysis of top-ranking content
- Keyword Analyzer: NeuronWriter-calibrated keyword brief
- Site Scanner: Fetch and cache all site content for internal linking

Runs as a parallel squad: SERP + Site Scanner run concurrently,
then Keyword Analyzer processes their combined output.
"""

import asyncio
import logging
import json
import hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx

from core.config import get_settings
from core.logs import agent_log
from services.seo_keywords import build_keyword_brief_from_ai
from services.sitemap import SitemapService

logger = logging.getLogger("growads.squads.research")

GOOGLE_SEARCH_ACTOR = "apify/google-search-scraper"


def _cache_dir() -> Path:
    directory = get_settings().data_path / "cache" / "research"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _get_cache_path(query: str) -> str:
    """Generate a consistent cache file path for a given query."""
    query_hash = hashlib.md5(query.lower().strip().encode('utf-8')).hexdigest()
    return str(_cache_dir() / f"{query_hash}.json")

def _read_from_cache(query: str, max_age_days: int = 7) -> dict | None:
    """Read research data from cache if it exists and is fresh enough."""
    cache_path = Path(_get_cache_path(query))

    if cache_path.exists():
        try:
            file_mod_time = datetime.fromtimestamp(cache_path.stat().st_mtime, tz=timezone.utc)
            if datetime.now(timezone.utc) - file_mod_time < timedelta(days=max_age_days):
                with open(cache_path, 'r', encoding='utf-8') as f:
                    logger.info(f"Using cached research for query: {query}")
                    return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to read cache for {query}: {e}")
    return None

def _save_to_cache(query: str, data: dict):
    """Save research data to local cache."""
    cache_path = _get_cache_path(query)
    try:
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"Failed to save cache for {query}: {e}")

# ─────────────────────────────────────────────────────────────
# Sub-Agent 1: SERP Deep Analyzer (Apify)
# ─────────────────────────────────────────────────────────────

async def _serp_deep_analyze(query: str, num_results: int = 8) -> dict:
    """
    Enhanced SERP analysis: fetches titles, snippets, URLs,
    and extracts competitor heading structures for outline planning.
    """
    token = get_settings().apify_api_token
    if not token:
        logger.info("Apify não configurado: sem análise de SERP.")
        return {"sources": [], "competitor_headings": [], "serp_questions": []}

    try:
        from apify_client import ApifyClient

        client = ApifyClient(token)
        run = await asyncio.to_thread(
            lambda: client.actor(GOOGLE_SEARCH_ACTOR).call(
                run_input={
                    "queries": query,
                    "maxPagesPerQuery": 1,
                    "resultsPerPage": num_results,
                    "countryCode": "br",
                    "languageCode": "pt-BR",
                    "mobileResults": False,
                },
                timeout_secs=60,
            )
        )

        items = list(client.dataset(run["defaultDatasetId"]).iterate_items())

        sources = []
        serp_questions = []

        for item in items:
            # Organic results
            organic = item.get("organicResults", [])[:num_results]
            for i, result in enumerate(organic):
                sources.append({
                    "url": result.get("url", ""),
                    "title": result.get("title", ""),
                    "snippet": result.get("description", ""),
                    "position": i + 1,
                    "engine": "apify_google"
                })

            # People Also Ask (for FAQ content)
            paa = item.get("peopleAlsoAsk", [])
            for q in paa[:5]:
                question = q.get("question", "")
                if question:
                    serp_questions.append({
                        "question": question,
                        "snippet": q.get("snippet", ""),
                    })

        return {
            "sources": sources,
            "serp_questions": serp_questions,
        }

    except Exception as e:
        logger.warning(f"SERP deep analysis failed (Apify): {e}")
        return {"sources": [], "serp_questions": []}

# ─────────────────────────────────────────────────────────────
# Sub-Agent 1.5: Deep Context Analyzer (Tavily)
# ─────────────────────────────────────────────────────────────

async def _tavily_search(query: str, search_depth: str = "advanced") -> list[dict]:
    """
    Uses Tavily to fetch deep contextual answers and recent information.
    Excellent fallback if Apify is blocked/out of credits, and a great
    complement for understanding the topic deeply.
    """
    api_key = get_settings().tavily_api_key
    if not api_key:
        logger.info("Tavily não configurado: sem busca de contexto.")
        return []

    headers = {"Content-Type": "application/json"}
    payload = {
        "api_key": api_key,
        "query": query,
        "search_depth": search_depth,
        "include_answer": False,
        "max_results": 5
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post("https://api.tavily.com/search", json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

            sources = []
            for res in data.get("results", []):
                sources.append({
                    "url": res.get("url", ""),
                    "title": res.get("title", ""),
                    "snippet": res.get("content", ""), # Tavily returns full content snippets
                    "engine": "tavily"
                })
            return sources
    except Exception as e:
        logger.warning(f"Tavily search failed: {e}")
        return []

# ─────────────────────────────────────────────────────────────
# Sub-Agent 2: Site Content Scanner
# ─────────────────────────────────────────────────────────────

async def _empty_site_index() -> dict:
    return {"articles": [], "categories": [], "total_articles": 0, "niche_articles": [], "all_articles_for_linking": []}


async def _scan_site_content(wp_url: str, niche: str) -> dict:
    """
    Fetches all published articles and categories from the target WP site.
    Returns structured site index for internal linking.
    """
    sitemap = SitemapService(wp_url)

    try:
        articles = await sitemap.get_published_articles(limit=100)
        categories = await sitemap.get_categories()

        site_index = {
            "articles": [
                {"url": a.get("url"), "title": a.get("title"), "categories": a.get("categories", [])}
                for a in articles
            ],
            "categories": categories,
            "total_articles": len(articles),
            "scanned_at": datetime.now(timezone.utc).isoformat(),
        }

        # Filter by niche relevance
        niche_lower = niche.lower()
        niche_articles = [
            a for a in site_index["articles"]
            if any(niche_lower in cat.lower() for cat in a.get("categories", []))
        ]

        site_index["niche_articles"] = niche_articles[:20]
        site_index["all_articles_for_linking"] = site_index["articles"][:30]

        return site_index

    except Exception as e:
        logger.warning(f"Site scan failed for {wp_url}: {e}")
        return {
            "articles": [],
            "categories": [],
            "total_articles": 0,
            "niche_articles": [],
            "all_articles_for_linking": [],
        }


# ─────────────────────────────────────────────────────────────
# Sub-Agent 3: Keyword Analyzer
# ─────────────────────────────────────────────────────────────

def _build_keyword_brief(
    focus_keyword: str,
    niche: str,
    sources: list[dict],
    serp_questions: list[dict],
) -> dict:
    """
    Builds NeuronWriter-calibrated keyword brief from SERP data.
    Enhanced with People Also Ask questions for FAQ section.
    """
    brief = build_keyword_brief_from_ai(focus_keyword, niche, sources)

    # Enrich with FAQ questions from SERP
    faq_questions = []
    for q in serp_questions:
        faq_questions.append(q["question"])

    brief_dict = brief.to_dict()
    brief_dict["faq_questions_from_serp"] = faq_questions

    return brief_dict


# ─────────────────────────────────────────────────────────────
# Squad Coordinator: Research Squad
# ─────────────────────────────────────────────────────────────

async def research_squad_run(state: dict) -> dict:
    """
    Run the full Research Squad pipeline:
    1. [Parallel] SERP Deep Analysis + Site Content Scan
    2. [Sequential] Keyword Brief Builder (uses SERP output)

    Returns enriched research data for the Content Squad.
    """
    goal = state.get("goal", "")
    niche = state.get("niche", "tecnologia")
    wp_url = state.get("wp_url") or ""

    await agent_log.node_start("research_squad", f"Research Squad: {goal}")

    # ── Check Cache First ───────────────────────────────────
    cached_data = _read_from_cache(goal)
    # Only scan site if a real wp_url was provided (skip default fallback to avoid log noise)
    site_task = _scan_site_content(wp_url, niche) if state.get("wp_url") else _empty_site_index()

    if cached_data:
        await agent_log.log_event("research_squad", "THINKING", "Using cached research data to save API credits.")
        all_sources = cached_data.get("all_sources", [])
        serp_questions = cached_data.get("serp_questions", [])
        site_index = await site_task
    else:
        # ── Step 1: Sequential Execution for Cost Saving ──────────────────────────
        await agent_log.log_event("research_squad", "THINKING",
            "Launching Primary Search: Tavily (Cost Saving Mode)")

        tavily_sources = await _tavily_search(goal)
        apify_sources = []
        serp_questions = []

        # Só chama o Apify (que é mais caro) se o Tavily não trouxer nada
        if not tavily_sources:
            await agent_log.log_event("research_squad", "THINKING",
                "Sem resultado do Tavily: tentando o Apify.")
            serp_result = await _serp_deep_analyze(goal, num_results=8)
            apify_sources = serp_result.get("sources", [])
            serp_questions = serp_result.get("serp_questions", [])

        site_index = await site_task

        # Merge sources (deduplicate by URL)
        all_sources = []
        seen_urls = set()

        for src in tavily_sources + apify_sources:
            url = src.get("url")
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_sources.append(src)

        # Save to cache
        if all_sources:
            _save_to_cache(goal, {
                "all_sources": all_sources,
                "serp_questions": serp_questions,
                "timestamp": datetime.now(timezone.utc).isoformat()
            })

    await agent_log.log_event("research_squad", "DECISION",
        f"Sources ready: Total unique: {len(all_sources)}. "
        f"PAA questions: {len(serp_questions)} | Site articles: {site_index.get('total_articles', 0)}",
        metadata={
            "total_unique_sources": len(all_sources),
            "serp_questions": len(serp_questions),
            "site_articles": site_index.get("total_articles", 0),
        })

    # ── Step 2: Keyword Brief ──────────────────────────────
    # Usa a lista combinada de fontes para gerar as keywords
    keyword_brief = _build_keyword_brief(goal, niche, all_sources, serp_questions)

    await agent_log.log_event("research_squad", "DECISION",
        f"Keyword brief: {len(keyword_brief.get('basic_terms', {}))} basic, "
        f"{len(keyword_brief.get('extended_terms', {}))} extended, "
        f"{len(keyword_brief.get('faq_questions_from_serp', []))} FAQ questions")

    # ── Extract trends ────────────────────────────────────
    trends = set()
    for src in all_sources:
        title_words = src.get("title", "").lower().split()
        for word in title_words:
            clean = word.strip(".,!?:;()")
            if len(clean) > 4 and clean.isalpha():
                goal_words = set(goal.lower().split())
                if clean not in goal_words:
                    trends.add(clean)

    # ── Compile output ────────────────────────────────────
    research_data = {
        "query": goal,
        "sources": all_sources,
        "trends": list(trends)[:15],
        "serp_questions": serp_questions,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    await agent_log.node_success("research_squad",
        f"Research complete: {len(all_sources)} SERP, "
        f"{site_index.get('total_articles', 0)} site articles, "
        f"{len(keyword_brief.get('basic_terms', {}))} keywords")

    return {
        "research_data": research_data,
        "keyword_brief": keyword_brief,
        "site_content_index": site_index.get("all_articles_for_linking", []),
        "messages": [{
            "role": "research_squad",
            "content": (
                f"Research Squad complete: {len(all_sources)} SERP results, "
                f"{len(serp_questions)} PAA questions, "
                f"{site_index.get('total_articles', 0)} site articles, "
                f"keyword brief ready."
            ),
        }],
    }
