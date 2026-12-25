"""
Analyzer Node
=========================
LangGraph node powered by Analysis Squad.
Runs AFTER Critic approval, BEFORE Publisher.
Provides content analysis report with citations, sentiment, trends, and revenue potential.
"""

from state import AgentState
from core.logs import agent_log
from squads.analysis_squad import analysis_squad_run


async def analyzer_node(state: AgentState) -> dict:
    """
    Content Analyzer — DataForSEO-powered analysis.

    Runs Analysis Squad with 3 parallel sub-agents:
    1. Citation Analyzer (summary + search)
    2. Sentiment Analyzer (6 emotions)
    3. Trend Analyzer (keyword momentum)

    Also calculates revenue potential estimates.
    """
    goal = state.get("goal", "")

    if not goal:
        return {
            "current_phase": "publishing",
            "messages": [{"role": "analyzer", "content": "No keyword — skipping analysis."}],
        }

    await agent_log.node_start("analyzer", f"Analyzing content: {goal}")

    report = await analysis_squad_run(keyword=goal, mode="full")
    if report.get("status") == "not_configured":
        return {
            "content_analysis_report": report,
            "current_phase": "publishing",
            "messages": [{"role": "analyzer", "content": report["message"]}],
        }

    # Log key metrics
    citations = report.get("citations", {})
    sentiment = report.get("sentiment", {})
    trends = report.get("trends", {})
    overall = report.get("overall_score", 0)

    await agent_log.log_event("analyzer", "DECISION",
        f"Score: {overall}/10 | Citations: {citations.get('citation_count', 0)} | "
        f"Sentiment: +{sentiment.get('positive_pct', 0)}% -{sentiment.get('negative_pct', 0)}% | "
        f"Trend: {trends.get('trend_direction', 'N/A')}",
        metadata={
            "overall_score": overall,
            "citation_count": citations.get("citation_count", 0),
            "positive_pct": sentiment.get("positive_pct", 0),
            "trend": trends.get("trend_direction", "N/A"),
        })

    await agent_log.node_success("analyzer",
        f"Analysis complete: {overall}/10 score, "
        f"{citations.get('citation_count', 0)} citations")

    return {
        "content_analysis_report": report,
        "current_phase": "publishing",
        "messages": [{
            "role": "analyzer",
            "content": (
                f"Content Analysis: {overall}/10 | "
                f"{citations.get('citation_count', 0)} citations, "
                f"{sentiment.get('positive_pct', 0)}% positive, "
                f"trend {trends.get('trend_direction', 'N/A')} "
                f"({trends.get('trend_percentage', 0):+.1f}%)"
            ),
        }],
    }
