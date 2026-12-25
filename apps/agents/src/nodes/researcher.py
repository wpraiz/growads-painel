"""
Nó de pesquisa
==============================================
Upgraded to use Research Squad for:
- Deep SERP analysis (titles, snippets, People Also Ask)
- Site content scanning (sitemap + existing articles)
- NeuronWriter-calibrated keyword brief generation
- All research sub-agents run in parallel
"""

import time
from state import AgentState
from core.logs import agent_log

from squads.research_squad import research_squad_run


async def researcher_node(state: AgentState) -> dict:
    """
    Researcher agent v3 — uses Research Squad for parallel deep analysis.

    Pipeline:
    1. START
    2. Research Squad executes:
       - SERP Deep Analyzer (Apify)
       - Site Content Scanner (WP REST API)
       - Keyword Brief Builder (NeuronWriter-style)
    3. Returns combined research data + keyword brief
    4. SUCCESS
    """
    goal = state.get("goal", "")
    niche = state.get("niche", "tecnologia")
    pm_context = state.get("pm_context", {})

    # PM context can override niche
    if pm_context and pm_context.get("niche"):
        niche = pm_context["niche"]

    start_time = time.time()

    # ─── Log: START ─────────────────────────────────────────
    await agent_log.node_start("researcher", f"Research Squad: {goal} (nicho: {niche})")

    # ─── Research Squad (parallel sub-agents) ────────────────
    squad_state = {
        "goal": goal,
        "niche": niche,
        "wp_url": state.get("wp_url", ""),
    }

    result = await research_squad_run(squad_state)

    # ─── Extract results ─────────────────────────────────────
    research_data = result.get("research_data", {})
    keyword_brief = result.get("keyword_brief", None)
    site_content_index = result.get("site_content_index", [])

    sources_count = len(research_data.get("sources", []))
    trends_count = len(research_data.get("trends", []))
    questions_count = len(research_data.get("serp_questions", []))
    elapsed = round(time.time() - start_time, 2)

    # ─── Log: TRACK USAGE ───────────────────────────────────
    await agent_log.log_event("researcher", "TOKEN_USAGE",
        f"Squad complete: {sources_count} SERP, {questions_count} PAA, "
        f"{len(site_content_index)} site links, keyword brief ready ({elapsed}s)",
        metadata={
            "sources_found": sources_count,
            "trends_extracted": trends_count,
            "serp_questions": questions_count,
            "site_links": len(site_content_index),
            "elapsed_seconds": elapsed,
        })

    # ─── Log: SUCCESS ───────────────────────────────────────
    await agent_log.node_success("researcher",
        f"Squad: {sources_count} fontes, {questions_count} PAA, "
        f"{trends_count} trends, {elapsed}s")

    return {
        "research_data": research_data,
        "keyword_brief": keyword_brief,
        "site_content_index": site_content_index,
        "messages": [{
            "role": "researcher",
            "content": (
                f"Research Squad complete: {sources_count} SERP, "
                f"{questions_count} People Also Ask, {trends_count} trends, "
                f"{len(site_content_index)} site links ({elapsed}s)."
            ),
        }],
    }
