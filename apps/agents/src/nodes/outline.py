"""
Outline Architect Node
==================================
Creates a detailed article outline using the Content Squad.
Runs AFTER Researcher, BEFORE Writer.

The outline provides:
- H2/H3 structure with keyword placement
- Word count targets per section
- Internal link assignments
- FAQ questions from SERP
- Table/list format recommendations
"""

from state import AgentState
from core.logs import agent_log
from squads.content_squad import content_squad_run


async def outline_node(state: AgentState) -> dict:
    """
    Outline Architect — creates detailed article plan before writing.

    Uses Content Squad's Outline Architect sub-agent with Gemini AI
    to plan article structure based on keyword brief and research data.
    """
    goal = state.get("goal", "")

    if not state.get("research_data"):
        return {
            "current_phase": "writing",
            "messages": [{"role": "outline", "content": "No research data — skipping outline."}],
        }

    await agent_log.node_start("outline", f"Architecting outline: {goal}")

    squad_state = {
        "goal": goal,
        "niche": state.get("niche", "tecnologia"),
        "keyword_brief": state.get("keyword_brief", {}),
        "research_data": state.get("research_data", {}),
        "site_content_index": state.get("site_content_index", []),
        "brand_profile": state.get("brand_profile", None),
    }

    result = await content_squad_run(squad_state)

    outline = result.get("article_outline", {})
    sections_count = len(outline.get("sections", []))

    await agent_log.node_success("outline",
        f"Outline ready: {sections_count} sections, "
        f"target {outline.get('total_target_words', 0)} words")

    return {
        "article_outline": outline,
        "current_phase": "writing",
        "messages": result.get("messages", []),
    }
