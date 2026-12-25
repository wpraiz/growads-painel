"""
DataForSEO API Client
=================================
HTTP client for DataForSEO v3 API with Basic Auth.

Endpoints:
- Content Analysis: Summary, Sentiment, Search, Phrase Trends
- On-Page: Task Post, Summary, Keyword Density

Auth: DATAFORSEO_USERNAME + DATAFORSEO_PASSWORD → Base64 Basic Auth.
All endpoints are Live (instant results, no POST/GET split).
"""

import base64
import logging
from typing import Any

import httpx

from core.config import get_settings

logger = logging.getLogger("growads.services.dataforseo")

DATAFORSEO_BASE_URL = "https://api.dataforseo.com/v3"


def _get_auth_header() -> dict[str, str]:
    """Build Basic Auth header for DataForSEO."""
    settings = get_settings()
    if settings.dataforseo_auth:
        return {"Authorization": f"Basic {settings.dataforseo_auth}"}

    if not settings.dataforseo_username or not settings.dataforseo_password:
        return {}
    cred = base64.b64encode(
        f"{settings.dataforseo_username}:{settings.dataforseo_password}".encode()
    ).decode()
    return {"Authorization": f"Basic {cred}"}


def is_configured() -> bool:
    return bool(_get_auth_header())


async def _post(endpoint: str, payload: list[dict]) -> dict:
    """Make a POST request to DataForSEO API."""
    headers = _get_auth_header()
    if not headers:
        return {"error": "DataForSEO credentials not configured"}

    headers["Content-Type"] = "application/json"
    url = f"{DATAFORSEO_BASE_URL}{endpoint}"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload, headers=headers)

            if resp.status_code == 200:
                data = resp.json()
                if data.get("status_code") == 20000:
                    return data
                else:
                    return {
                        "error": data.get("status_message", "Unknown API error"),
                        "status_code": data.get("status_code"),
                    }
            else:
                return {
                    "error": f"HTTP {resp.status_code}",
                    "body": resp.text[:500],
                }

    except Exception as e:
        logger.error(f"DataForSEO request failed: {e}")
        return {"error": str(e)}


# ─────────────────────────────────────────────────────────────
# Content Analysis API
# ─────────────────────────────────────────────────────────────

async def content_analysis_summary(
    keyword: str,
    page_types: list[str] | None = None,
) -> dict:
    """
    Get citation overview for a keyword.
    Returns: total_count, top_domains, sentiment breakdown, categories.
    """
    payload = [{
        "keyword": keyword,
        "page_type": page_types or ["blogs", "news", "ecommerce", "organization"],
        "internal_list_limit": 10,
        "positive_connotation_threshold": 0.4,
    }]

    result = await _post("/content_analysis/summary/live", payload)
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        if task["status_code"] != 20000:
            return {"error": task.get("status_message", "Task failed")}

        items = task.get("result", [])
        if not items:
            return {"total_count": 0, "data": None}

        data = items[0]
        return {
            "total_count": data.get("total_count", 0),
            "rank": data.get("rank", 0),
            "top_domains": data.get("top_domains", []),
            "sentiment_connotations": data.get("sentiment_connotations", {}),
            "connotation_types": data.get("connotation_types", {}),
            "text_categories": data.get("text_categories", []),
            "page_categories": data.get("page_categories", []),
            "page_types": data.get("page_types", {}),
            "countries": data.get("countries", []),
            "languages": data.get("languages", []),
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}


async def content_analysis_sentiment(
    keyword: str,
    page_types: list[str] | None = None,
) -> dict:
    """
    Get granular sentiment analysis for keyword citations.
    Returns: sentiment breakdown by connotation type + top domains per sentiment.
    """
    payload = [{
        "keyword": keyword,
        "page_type": page_types or ["blogs", "news", "ecommerce", "organization"],
        "internal_list_limit": 10,
        "positive_connotation_threshold": 0.4,
        "sentiments_connotation_threshold": 0.4,
    }]

    result = await _post("/content_analysis/sentiment_analysis/live", payload)
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        if task["status_code"] != 20000:
            return {"error": task.get("status_message", "Task failed")}

        items = task.get("result", [])
        if not items:
            return {"data": None}

        data = items[0]
        return {
            "total_count": data.get("total_count", 0),
            "sentiment_connotations": data.get("sentiment_connotations", {}),
            "connotation_types": data.get("connotation_types", {}),
            "top_domains": data.get("top_domains", []),
            "page_types": data.get("page_types", {}),
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}


async def content_analysis_search(
    keyword: str,
    limit: int = 10,
    page_types: list[str] | None = None,
) -> dict:
    """
    Find external citations/mentions of a keyword.
    Returns: list of citing pages with quality scores, sentiment, domain rank.
    """
    payload = [{
        "keyword": keyword,
        "page_type": page_types or ["blogs", "news", "ecommerce", "organization"],
        "search_mode": "as_is",
        "limit": limit,
        "order_by": ["content_info.sentiment_connotations.happiness,desc"],
    }]

    result = await _post("/content_analysis/search/live", payload)
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        if task["status_code"] != 20000:
            return {"error": task.get("status_message", "Task failed")}

        res = task.get("result", [{}])[0]
        items = res.get("items", [])

        citations = []
        for item in items:
            content_info = item.get("content_info", {})
            citations.append({
                "url": item.get("url", ""),
                "domain": item.get("domain", ""),
                "title": item.get("title", ""),
                "snippet": content_info.get("snippet", ""),
                "domain_rank": item.get("domain_rank", 0),
                "url_rank": item.get("url_rank", 0),
                "spam_score": item.get("spam_score", 0),
                "content_quality_score": content_info.get("content_quality_score", 0),
                "sentiment": content_info.get("connotation_types", {}),
                "connotations": content_info.get("sentiment_connotations", {}),
                "date_published": content_info.get("date_published"),
                "author": content_info.get("author", ""),
            })

        return {
            "total_count": res.get("total_count", 0),
            "citations": citations,
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}


async def content_analysis_phrase_trends(
    keyword: str,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    """
    Get keyword citation trend over time.
    Returns: data points with date + citation count.
    """
    payload_item: dict[str, Any] = {
        "keyword": keyword,
        "page_type": ["blogs", "news"],
    }
    if date_from:
        payload_item["date_from"] = date_from
    if date_to:
        payload_item["date_to"] = date_to

    result = await _post("/content_analysis/phrase_trends/live", [payload_item])
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        if task["status_code"] != 20000:
            return {"error": task.get("status_message", "Task failed")}

        items = task.get("result", [])
        if not items:
            return {"data_points": []}

        data = items[0]
        return {
            "total_count": data.get("total_count", 0),
            "data_points": data.get("items", []),
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}


# ─────────────────────────────────────────────────────────────
# On-Page API
# ─────────────────────────────────────────────────────────────

async def onpage_task_post(
    url: str,
    max_pages: int = 1,
    calculate_keyword_density: bool = True,
) -> dict:
    """
    Submit a URL for on-page crawling.
    Returns: task_id for retrieving results later.
    """
    payload = [{
        "target": url,
        "max_crawl_pages": max_pages,
        "calculate_keyword_density": calculate_keyword_density,
        "store_raw_html": False,
        "load_resources": False,
        "enable_javascript": False,
    }]

    result = await _post("/on_page/task_post", payload)
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        task_id = task.get("id", "")
        return {
            "task_id": task_id,
            "status": task.get("status_message", ""),
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}


async def onpage_summary(task_id: str) -> dict:
    """
    Get on-page crawl summary results.
    Returns: page metrics, issues, checks.
    """
    result = await _post(f"/on_page/summary/{task_id}", [])
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        if task["status_code"] != 20000:
            return {"error": task.get("status_message", "Task failed")}

        items = task.get("result", [])
        if not items:
            return {"data": None}

        return {
            "data": items[0],
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}


async def onpage_keyword_density(task_id: str) -> dict:
    """
    Get keyword density data from an on-page crawl.
    Returns: keyword frequency and density metrics.
    """
    payload = [{
        "id": task_id,
        "limit": 50,
        "order_by": ["frequency,desc"],
    }]

    result = await _post("/on_page/keyword_density", payload)
    if "error" in result:
        return result

    try:
        task = result["tasks"][0]
        if task["status_code"] != 20000:
            return {"error": task.get("status_message", "Task failed")}

        res = task.get("result", [{}])[0]
        items = res.get("items", [])

        return {
            "keywords": items,
            "total_count": res.get("total_count", 0),
            "cost": task.get("cost", 0),
        }
    except (KeyError, IndexError) as e:
        return {"error": f"Parse error: {e}"}
