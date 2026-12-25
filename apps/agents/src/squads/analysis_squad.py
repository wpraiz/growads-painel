"""
Analysis Squad
==========================
5th squad: Content analysis via DataForSEO APIs.

Sub-agents (parallel):
1. Citation Analyzer  → Content Analysis Summary + Search
2. Sentiment Analyzer → Sentiment Analysis (6 emotions)
3. Trend Analyzer     → Phrase Trends (keyword momentum)

Runs:
- Post-article: after Critic approval, before Publisher (included in price)
- Standalone: via /api/analysis/analyze endpoint (costs 3 credits)
"""

import asyncio
import logging
from datetime import datetime, timezone

from services.dataforseo_client import is_configured
from core.logs import agent_log
from services.dataforseo_client import (
    content_analysis_summary,
    content_analysis_sentiment,
    content_analysis_search,
    content_analysis_phrase_trends,
)

logger = logging.getLogger("growads.squads.analysis")


# ─────────────────────────────────────────────────────────────
# Sub-Agent 1: Citation Analyzer
# ─────────────────────────────────────────────────────────────

async def _analyze_citations(keyword: str) -> dict:
    """
    Analyze external citations/mentions of the keyword across the web.
    Uses Content Analysis Summary + Search endpoints.
    """
    try:
        # Run summary and search in parallel
        summary_task = content_analysis_summary(keyword)
        search_task = content_analysis_search(keyword, limit=10)

        summary, search = await asyncio.gather(summary_task, search_task)

        if "error" in summary:
            summary = {"total_count": 0, "top_domains": []}
        if "error" in search:
            search = {"total_count": 0, "citations": []}

        # Extract top citing domains
        top_domains = []
        for d in summary.get("top_domains", [])[:10]:
            if isinstance(d, dict):
                top_domains.append({
                    "domain": d.get("domain", ""),
                    "count": d.get("count", 0),
                    "rank": d.get("rank", 0),
                })
            elif isinstance(d, str):
                top_domains.append({"domain": d, "count": 0, "rank": 0})

        # Extract best citations
        citations = []
        total_quality = 0
        for c in search.get("citations", []):
            quality = c.get("content_quality_score", 0)
            total_quality += quality
            citations.append({
                "url": c.get("url", ""),
                "domain": c.get("domain", ""),
                "title": c.get("title", ""),
                "snippet": c.get("snippet", "")[:200],
                "domain_rank": c.get("domain_rank", 0),
                "quality_score": quality,
                "sentiment": c.get("sentiment", {}),
                "date": c.get("date_published"),
            })

        avg_quality = (total_quality / len(citations)) if citations else 0

        return {
            "citation_count": summary.get("total_count", 0),
            "top_citing_domains": top_domains,
            "top_citations": citations[:10],
            "avg_content_quality": round(avg_quality, 2),
            "page_types_distribution": summary.get("page_types", {}),
        }

    except Exception as e:
        logger.error(f"Citation analysis failed: {e}")
        return {"citation_count": 0, "error": str(e)}


# ─────────────────────────────────────────────────────────────
# Sub-Agent 2: Sentiment Analyzer
# ─────────────────────────────────────────────────────────────

async def _analyze_sentiment(keyword: str) -> dict:
    """
    Analyze sentiment breakdown for keyword citations.
    Returns: polarity (pos/neg/neutral) + 6 emotion connotations.
    """
    try:
        result = await content_analysis_sentiment(keyword)

        if "error" in result:
            return {"error": result["error"]}

        connotation_types = result.get("connotation_types", {})
        sentiment_connotations = result.get("sentiment_connotations", {})

        # Calculate percentages
        total = sum(connotation_types.values()) if connotation_types else 1
        positive_pct = round((connotation_types.get("positive", 0) / total) * 100, 1) if total else 0
        negative_pct = round((connotation_types.get("negative", 0) / total) * 100, 1) if total else 0
        neutral_pct = round((connotation_types.get("neutral", 0) / total) * 100, 1) if total else 0

        # Emotion scores (0-1 scale)
        emotions = {
            "anger": sentiment_connotations.get("anger", 0),
            "happiness": sentiment_connotations.get("happiness", 0),
            "love": sentiment_connotations.get("love", 0),
            "sadness": sentiment_connotations.get("sadness", 0),
            "share": sentiment_connotations.get("share", 0),
            "fun": sentiment_connotations.get("fun", 0),
        }

        # Dominant emotion
        dominant = max(emotions, key=emotions.get) if any(emotions.values()) else "neutral"

        return {
            "positive_pct": positive_pct,
            "negative_pct": negative_pct,
            "neutral_pct": neutral_pct,
            "emotions": emotions,
            "dominant_emotion": dominant,
            "raw_connotation_types": connotation_types,
            "total_citations_analyzed": result.get("total_count", 0),
        }

    except Exception as e:
        logger.error(f"Sentiment analysis failed: {e}")
        return {"positive_pct": 0, "negative_pct": 0, "neutral_pct": 0, "error": str(e)}


# ─────────────────────────────────────────────────────────────
# Sub-Agent 3: Trend Analyzer
# ─────────────────────────────────────────────────────────────

async def _analyze_trends(keyword: str) -> dict:
    """
    Analyze keyword citation trends over time.
    Returns: data points + trend direction.
    """
    try:
        result = await content_analysis_phrase_trends(keyword)

        if "error" in result:
            return {"error": result["error"]}

        data_points = result.get("data_points", [])

        # Calculate trend direction
        if len(data_points) >= 2:
            # Compare recent vs older data
            mid = len(data_points) // 2
            older_avg = sum(dp.get("count", 0) for dp in data_points[:mid]) / max(mid, 1)
            recent_avg = sum(dp.get("count", 0) for dp in data_points[mid:]) / max(len(data_points) - mid, 1)

            if recent_avg > older_avg * 1.1:
                trend = "rising"
                trend_pct = round(((recent_avg - older_avg) / max(older_avg, 1)) * 100, 1)
            elif recent_avg < older_avg * 0.9:
                trend = "declining"
                trend_pct = round(((older_avg - recent_avg) / max(older_avg, 1)) * 100, 1) * -1
            else:
                trend = "stable"
                trend_pct = 0.0
        else:
            trend = "insufficient_data"
            trend_pct = 0.0

        # Format data points for sparkline
        sparkline_data = []
        for dp in data_points[-30:]:  # Last 30 data points
            sparkline_data.append({
                "date": dp.get("date", ""),
                "count": dp.get("count", 0),
            })

        return {
            "trend_direction": trend,
            "trend_percentage": trend_pct,
            "total_count": result.get("total_count", 0),
            "sparkline_data": sparkline_data,
            "data_point_count": len(data_points),
        }

    except Exception as e:
        logger.error(f"Trend analysis failed: {e}")
        return {"trend_direction": "error", "error": str(e)}


# ─────────────────────────────────────────────────────────────
# Revenue Potential Calculator
# ─────────────────────────────────────────────────────────────

def _calculate_revenue_potential(
    citation_count: int,
    sentiment_positive_pct: float,
    trend_direction: str,
    avg_quality: float,
) -> dict:
    """
    Estimate revenue potential if article gets X pageviews.
    Based on: citation authority, sentiment, trend momentum.
    """
    # Base CPM (cost per 1000 impressions) for BR market
    base_cpm_brl = 8.0  # R$ 8 per 1000 pageviews (AdSense avg BR)

    # Multipliers
    quality_mult = 1.0 + (avg_quality / 10) * 0.5  # 0-50% bonus
    sentiment_mult = 1.0 + (sentiment_positive_pct / 100) * 0.3  # 0-30% bonus
    trend_mult = 1.2 if trend_direction == "rising" else (0.8 if trend_direction == "declining" else 1.0)
    authority_mult = 1.0 + min(citation_count / 1000, 0.5)  # 0-50% bonus

    effective_cpm = base_cpm_brl * quality_mult * sentiment_mult * trend_mult * authority_mult

    # Affiliate bonus (avg 2% conversion, R$25 avg commission)
    affiliate_rate = 0.02
    affiliate_commission = 25.0

    scenarios = {}
    for views in [1000, 5000, 10000, 50000, 100000]:
        ad_revenue = (views / 1000) * effective_cpm
        affiliate_revenue = views * affiliate_rate * affiliate_commission * 0.01  # 1% click-through
        total = round(ad_revenue + affiliate_revenue, 2)
        scenarios[f"{views}_views"] = {
            "ad_revenue": round(ad_revenue, 2),
            "affiliate_revenue": round(affiliate_revenue, 2),
            "total_revenue": total,
        }

    return {
        "effective_cpm_brl": round(effective_cpm, 2),
        "scenarios": scenarios,
        "multipliers": {
            "quality": round(quality_mult, 2),
            "sentiment": round(sentiment_mult, 2),
            "trend": round(trend_mult, 2),
            "authority": round(authority_mult, 2),
        },
    }


# ─────────────────────────────────────────────────────────────
# Squad Coordinator: Analysis Squad
# ─────────────────────────────────────────────────────────────

async def analysis_squad_run(keyword: str, mode: str = "full") -> dict:
    """
    Run the full Analysis Squad pipeline:
    1. [Parallel] Citation + Sentiment + Trend analysis
    2. [Sequential] Revenue potential calculation
    3. [Sequential] Final report compilation

    Args:
        keyword: Focus keyword to analyze
        mode: 'full' (all 3 sub-agents) or 'quick' (citations only)

    Returns: ContentAnalysisReport dict
    """
    if not is_configured():
        return {
            "keyword": keyword,
            "mode": mode,
            "status": "not_configured",
            "message": "DataForSEO não configurado: análise não feita.",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    await agent_log.node_start("analysis_squad", f"Analysis Squad: {keyword}")

    # ── Step 1: Parallel sub-agents ──
    await agent_log.log_event("analysis_squad", "THINKING",
        f"Launching {'3' if mode == 'full' else '1'} parallel sub-agents for '{keyword}'")

    if mode == "full":
        citation_task = _analyze_citations(keyword)
        sentiment_task = _analyze_sentiment(keyword)
        trend_task = _analyze_trends(keyword)

        citations, sentiment, trends = await asyncio.gather(
            citation_task, sentiment_task, trend_task
        )
    else:
        citations = await _analyze_citations(keyword)
        sentiment = {"positive_pct": 50, "negative_pct": 10, "neutral_pct": 40, "emotions": {}}
        trends = {"trend_direction": "stable", "trend_percentage": 0}

    # ── Step 2: Revenue potential ──
    revenue = _calculate_revenue_potential(
        citation_count=citations.get("citation_count", 0),
        sentiment_positive_pct=sentiment.get("positive_pct", 50),
        trend_direction=trends.get("trend_direction", "stable"),
        avg_quality=citations.get("avg_content_quality", 5),
    )

    # ── Step 3: Compile report ──
    report = {
        "keyword": keyword,
        "mode": mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "citations": citations,
        "sentiment": sentiment,
        "trends": trends,
        "revenue_potential": revenue,
        "overall_score": _compute_overall_score(citations, sentiment, trends),
    }

    await agent_log.node_success("analysis_squad",
        f"Analysis complete: {citations.get('citation_count', 0)} citations, "
        f"{sentiment.get('positive_pct', 0)}% positive, "
        f"trend: {trends.get('trend_direction', 'N/A')}")

    return report


def _compute_overall_score(citations: dict, sentiment: dict, trends: dict) -> float:
    """Compute a 0-10 overall content opportunity score."""
    score = 5.0  # Base

    # Citation volume bonus
    count = citations.get("citation_count", 0)
    if count > 10000:
        score += 2.0
    elif count > 1000:
        score += 1.5
    elif count > 100:
        score += 1.0
    elif count > 10:
        score += 0.5

    # Quality bonus
    quality = citations.get("avg_content_quality", 0)
    score += min(quality / 5, 1.0)

    # Sentiment bonus
    positive = sentiment.get("positive_pct", 0)
    if positive > 60:
        score += 1.0
    elif positive > 40:
        score += 0.5

    # Trend bonus
    direction = trends.get("trend_direction", "stable")
    if direction == "rising":
        score += 1.5
    elif direction == "declining":
        score -= 0.5

    return round(min(max(score, 0), 10), 1)
