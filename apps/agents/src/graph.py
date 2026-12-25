"""
GrowAds Painel: grafo dos agentes (LangGraph)

Builds the LangGraph StateGraph with hierarchical squad topology:
- Supervisor: orchestrates everything, only talks to Human and PM
- PM (Evolution Agent): clean context, metadata only, persistent memory
- Squads:
  - Research Squad: SERP + Site Scanner + Keyword Analyzer (researcher node)
  - Content Squad: Outline Architect (outline node) + Writer + SEO Enricher
  - Quality Squad: Critic (with keyword compliance) + schema validation
  - Publishing Squad: Image Optimizer + WP Publisher (publisher node)

Pipeline (v4 — accelerated):
  Supervisor → PM → Researcher → Outline → Writer → SEO Enricher → Fact Checker → Critic → Supervisor (retry/approve) → Publisher

Optimizations (v4):
  - PM → Researcher (direct, skip supervisor)
  - Outline → Writer (direct, skip supervisor)
  - Fact Checker → Critic (direct, skip supervisor)
  - Supervisor only handles: entry, retry loop, approval, publishing
"""

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from state import AgentState
from nodes.supervisor import supervisor_node
from nodes.pm import evolution_agent_node
from nodes.researcher import researcher_node
from nodes.outline import outline_node
from nodes.writer import writer_node
from nodes.critic import critic_node
from nodes.analyzer import analyzer_node
from nodes.publisher import publisher_node
from nodes.seo_enricher import seo_enricher_node
from nodes.fact_checker import fact_checker_node
from nodes.expander import expander_node
from nodes.synthesizer import synthesizer_node
from nodes.ingestor import ingestor_node
from services.telemetry import log_agent_event, report_agent_error

async def resilient_node_wrapper(node_func, state: AgentState):
    """Prevents graph crashes by catching node exceptions."""
    node_name = node_func.__name__
    try:
        await log_agent_event(node_name, "start", f"Iniciando nó {node_name}")
        result = await node_func(state)
        await log_agent_event(node_name, "success", f"Nó {node_name} concluído com sucesso")
        return result
    except Exception as e:
        await report_agent_error(node_name, str(e))
        return {
            "error": str(e),
            "messages": [{"role": "system", "content": f"Erro crítico no agente {node_name}: {e}"}],
            "retry_count": state.retry_count + 1
        }

def route_after_supervisor(state: AgentState) -> str:
    """Route based on supervisor's current phase decision."""
    phase = state.get("current_phase", "planning")

    # Sem rascunho depois de um erro não há o que revisar: encerra.
    if state.retry_count >= 3 or (state.error and not state.draft):
        return END

    match phase:
        case "planning":
            return "pm"
        case "researching":
            return "researcher"
        case "outlining":
            return "outline"
        case "writing":
            return "writer"
        case "enriching":
            return "seo_enricher"
        case "fact_checking": # Novo estado para o roteamento
            return "fact_checker"
        case "expanding":
            return "expander"
        case "synthesizing":
            return "synthesizer"
        case "reviewing":
            return "critic"
        case "analyzing":
            return "analyzer"
        case "awaiting_approval":
            return END
        case "publishing":
            return "publisher"
        case "ingesting":
            return "ingestor"
        case "done" | "failed":
            return END
        case _:
            return "pm"


def route_after_writer(state: AgentState) -> str:
    """Sem rascunho (o modelo não respondeu) o pipeline para aqui."""
    return "seo_enricher" if state.draft and state.current_phase != "failed" else END


def route_after_pm(state: AgentState) -> str:
    """After PM provides context, always return to Supervisor."""
    return "supervisor"


def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)

    def _wrap(node_func):
        """Create an async wrapper for a node function (Python has no async lambda)."""
        async def _wrapped(s):
            return await resilient_node_wrapper(node_func, s)
        _wrapped.__name__ = node_func.__name__
        return _wrapped

    # --- Nodes wrapped for resilience ---
    graph.add_node("supervisor", _wrap(supervisor_node))
    graph.add_node("pm", _wrap(evolution_agent_node))
    graph.add_node("researcher", _wrap(researcher_node))
    graph.add_node("outline", _wrap(outline_node))
    graph.add_node("writer", _wrap(writer_node))
    graph.add_node("seo_enricher", _wrap(seo_enricher_node))
    graph.add_node("fact_checker", _wrap(fact_checker_node))
    graph.add_node("expander", _wrap(expander_node))
    graph.add_node("synthesizer", _wrap(synthesizer_node))
    graph.add_node("critic", _wrap(critic_node))
    graph.add_node("analyzer", _wrap(analyzer_node))
    graph.add_node("publisher", _wrap(publisher_node))
    graph.add_node("ingestor", _wrap(ingestor_node))

    # --- Edges (v4 — accelerated pipeline) ---
    graph.set_entry_point("supervisor")
    graph.add_conditional_edges("supervisor", route_after_supervisor)

    # Direct linear chain (skip supervisor bounces)
    graph.add_edge("pm", "researcher")              # PM → Researcher (was pm → supervisor → researcher)
    graph.add_edge("researcher", "outline")          # Researcher → Outline (already direct)
    graph.add_edge("outline", "writer")              # Outline → Writer (was outline → supervisor → writer)
    graph.add_conditional_edges("writer", route_after_writer, ["seo_enricher", END])
    graph.add_edge("seo_enricher", "fact_checker")   # SEO → Fact Check (already direct)
    graph.add_edge("fact_checker", "critic")         # Fact Check → Critic (was fact_checker → supervisor → critic)

    # Nodes that need supervisor decisions (retry loop, approval, publishing)
    graph.add_edge("critic", "supervisor")           # Critic → Supervisor (retry if score low)
    graph.add_edge("expander", "supervisor")         # Expander → Supervisor → Review
    graph.add_edge("synthesizer", "supervisor")      # Synthesizer → Supervisor → Enrich
    graph.add_edge("analyzer", "publisher")          # Analyzer → Publisher (direct)
    graph.add_edge("publisher", "ingestor")          # Publisher → Ingestor (direct)
    graph.add_edge("ingestor", "supervisor")         # Ingestor → Supervisor → Done

    return graph


def compile_graph(checkpointer=None):
    """
    Compile the graph with optional checkpointer.

    For development: MemorySaver (in-memory)
    For production: PostgresSaver (persistent)

    interrupt_before=["publisher"] enables Human-in-the-Loop
    before any content is actually published.
    """
    graph = build_graph()

    if checkpointer is None:
        checkpointer = MemorySaver()

    return graph.compile(
        checkpointer=checkpointer,
        interrupt_before=["publisher"],  # Human approval required before publish
    )


# --- Quick test ---
if __name__ == "__main__":
    import logging as _logging
    _logging.basicConfig(level=_logging.INFO)
    _logger = _logging.getLogger(__name__)
    app = compile_graph()
    _logger.info("Grafo compilado")
    _logger.info("   Nodes: %s", list(app.get_graph().nodes.keys()))
    _logger.info("   Entry: supervisor")
    _logger.info("   Pipeline (v4): PM→Researcher→Outline→Writer→SEO→FactCheck→Critic→Supervisor(retry/publish)")
    _logger.info("   Breakpoint: before publisher (Human-in-the-Loop)")
