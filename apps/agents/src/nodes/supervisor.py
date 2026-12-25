"""
Nó supervisor: decide a próxima etapa a partir do estado. Não escreve conteúdo.
"""

from state import AgentState
from core.logs import agent_log


SUPERVISOR_SYSTEM_PROMPT = """Você é o Supervisor do GrowAds Painel.

Seu papel é ORQUESTRAR, não executar. Você:
1. Recebe metas do Chefe (humano)
2. Consulta o Agente de Evolução (PM) para saber o histórico do projeto
3. Delega tarefas a agentes especializados (Pesquisador, Redator, Crítico)
4. Compila resultados e apresenta ao Chefe para aprovação
5. Registra decisões no PM após aprovação

REGRAS:
- NUNCA escreva artigos diretamente
- NUNCA publique sem aprovação humana
- SEMPRE consulte o PM antes de iniciar uma nova tarefa
- Resuma dados brutos dos workers antes de apresentar ao Chefe
- Mantenha comunicação concisa e profissional
"""


async def supervisor_node(state: AgentState) -> dict:
    """
    Supervisor decision-making node .

    Decides the next phase based on current state:
    - No PM context? → planning (consult PM first)
    - Has PM context but no research? → researching
    - Has research but no draft? → writing
    - Has draft but no review? → reviewing
    - Has approved review? → publishing
    - Published? → done
    """
    current_phase = state.get("current_phase", "planning")

    # ─── Log: START ─────────────────────────────────────────
    await agent_log.node_start("supervisor", f"Fase atual: {current_phase}")

    # Phase 1: Need PM context first
    if state.get("pm_context") is None:
        await agent_log.log_event("supervisor", "DECISION", "Sem contexto PM → delegando ao PM")
        result = {
            "current_phase": "planning",
            "supervisor_notes": "Consultando PM para contexto do projeto...",
            "messages": [{"role": "supervisor", "content": "Iniciando — consultando PM para contexto."}],
        }
        await agent_log.node_success("supervisor", "Fase: planning → PM")
        return result

    # Phase 2: Need research
    if state.get("research_data") is None:
        await agent_log.log_event("supervisor", "DECISION",
            "PM context OK → delegando pesquisa ao Researcher",
            metadata={"niche": state.get("niche", "tecnologia")})
        result = {
            "current_phase": "researching",
            "supervisor_notes": "PM context recebido. Delegando pesquisa.",
            "messages": [{"role": "supervisor", "content": "PM respondeu. Delegando ao Pesquisador."}],
        }
        await agent_log.node_success("supervisor", "Fase: researching → Researcher")
        return result

    # Phase 3: Need outline (runs after research, via direct graph edge)
    # Note: researcher → outline is a direct edge always, so this is a fallback
    if state.get("research_data") and state.get("article_outline") is None and state.get("draft") is None:
        await agent_log.log_event("supervisor", "DECISION",
            "Research OK, outline needed → delegando ao Outline Architect")
        result = {
            "current_phase": "outlining",
            "supervisor_notes": "Pesquisa completa. Gerando outline do artigo.",
            "messages": [{"role": "supervisor", "content": "Pesquisa OK. Delegando ao Outline Architect."}],
        }
        await agent_log.node_success("supervisor", "Fase: outlining → Outline")
        return result

    # Phase 4: Need draft
    if state.get("draft") is None:
        outline = state.get("article_outline", {})
        sections = outline.get("sections", []) if outline else []
        total_target = outline.get("total_target_words", 0) if outline else 0

        # DECISION: Parallel or One-shot?
        # Se o artigo for > 2000 palavras ou tiver muitas seções, usamos Map-Reduce
        if total_target > 99999 or len(sections) > 99:  # Map-Reduce DISABLED (loop bug — TODO fix)
            # Map-Reduce Mode
            parts = state.get("draft_parts", [])

            if len(parts) < len(sections):
                # Ainda faltam seções para escrever
                next_section_idx = len(parts)
                next_sec = sections[next_section_idx]

                await agent_log.log_event("supervisor", "DECISION",
                    f"Modo Map-Reduce (Mega-Artigo): {len(parts)}/{len(sections)} seções prontas. Delegando seção {next_section_idx+1}.",
                    metadata={"section": next_sec.get("heading"), "total_sections": len(sections)})

                return {
                    "current_phase": "writing",
                    "target_section": next_sec,
                    "supervisor_notes": f"Escrevendo seção: {next_sec.get('heading')}",
                    "messages": [{"role": "supervisor", "content": f"Escrevendo seção {next_section_idx+1} de {len(sections)}."}]
                }
            else:
                # Todas as seções escritas -> Sintetizar
                return {
                    "current_phase": "synthesizing",
                    "supervisor_notes": "Todas as seções prontas. Sintetizando rascunho final...",
                    "messages": [{"role": "supervisor", "content": "Seções concluídas. Iniciando síntese."}]
                }

        # One-shot Mode (Default)
        research = state["research_data"]
        sources_count = len(research.get("sources", []))
        sections_count = len(sections)
        await agent_log.log_event("supervisor", "DECISION",
            f"Modo One-shot: Pesquisa OK ({sources_count} fontes), Outline OK ({sections_count} seções) → delegando ao Writer",
            metadata={"sources": sources_count, "outline_sections": sections_count})
        result = {
            "current_phase": "writing",
            "supervisor_notes": f"Pesquisa ({sources_count} fontes) + Outline ({sections_count} seções) prontos. Delegando redação.",
            "messages": [{"role": "supervisor", "content": "Pesquisa + Outline prontos. Delegando ao Redator."}],
        }
        await agent_log.node_success("supervisor", "Fase: writing → Writer")
        return result

    # Phase 4.1: Fact Checking (NEW in Phase 3)
    if state.get("fact_check_report") is None:
        await agent_log.log_event("supervisor", "DECISION", "Draft pronto -> Verificando fatos no Golden Dataset")
        return {
            "current_phase": "fact_checking",
            "supervisor_notes": "Rascunho recebido. Validando informações contra o banco de conhecimento.",
            "messages": [{"role": "supervisor", "content": "Rascunho concluído. Iniciando Fact-check semântico."}]
        }

    # Phase 5: Need SEO review
    if state.get("seo_review") is None:
        draft_len = len(state.get("draft", "").split())
        await agent_log.log_event("supervisor", "DECISION",
            f"Draft OK ({draft_len} palavras) → delegando ao Critic",
            metadata={"draft_word_count": draft_len})
        result = {
            "current_phase": "reviewing",
            "supervisor_notes": "Rascunho pronto. Enviando para revisão SEO.",
            "messages": [{"role": "supervisor", "content": "Rascunho recebido. Delegando ao Crítico SEO."}],
        }
        await agent_log.node_success("supervisor", "Fase: reviewing → Critic")
        return result

    # Phase 5: Review done — need human approval
    review = state["seo_review"]
    if not review.get("approved", False):
        # Score too low — send back to writer (max 3 retries)
        retry_count = sum(1 for m in state.get("messages", [])
                        if m.get("role") == "writer")

        if retry_count >= 3:
            await agent_log.log_event("supervisor", "DECISION",
                f"Score {review['score']}/10 — 3 tentativas esgotadas → needs_human_review",
                metadata={"score": review["score"], "retries": retry_count})
            result = {
                "current_phase": "awaiting_approval",
                "supervisor_notes": f"Score {review['score']}/10 após 3 tentativas. Requer revisão humana.",
                "messages": [{"role": "supervisor", "content": f"3 tentativas esgotadas (score: {review['score']}/10). Solicitando revisão humana."}],
            }
            await agent_log.node_success("supervisor", "Fase: awaiting_approval (3x retry limit)")
            return result

        await agent_log.log_event("supervisor", "DECISION",
            f"Score {review['score']}/10 — abaixo do threshold → rewrite #{retry_count + 1}",
            metadata={"score": review["score"], "retry": retry_count + 1})
        result = {
            "current_phase": "writing",
            "supervisor_notes": f"Score SEO: {review['score']}/10. Reescrevendo (tentativa {retry_count + 1}/3).",
            "messages": [{"role": "supervisor", "content": f"Score {review['score']}/10 — reenviando ao Redator (tentativa {retry_count + 1}/3)."}],
        }
        await agent_log.node_success("supervisor", f"Fase: writing → rewrite #{retry_count + 1}")
        return result

    if state.get("human_approval") is None:
        await agent_log.log_event("supervisor", "DECISION",
            f"Score {review['score']}/10 ✅ — aguardando aprovação humana",
            metadata={"score": review["score"]})
        result = {
            "current_phase": "awaiting_approval",
            "supervisor_notes": f"Score SEO: {review['score']}/10 ✅. Aguardando aprovação do Chefe.",
            "messages": [{"role": "supervisor", "content": f"Artigo aprovado pelo Crítico ({review['score']}/10). Apresentando ao Chefe."}],
        }
        await agent_log.node_success("supervisor", f"Fase: awaiting_approval (score: {review['score']})")
        return result

    # Phase 6: Human approved — run content analysis before publishing
    if state["human_approval"] and state.get("published_url") is None:
        # Check if content analysis already done
        if state.get("content_analysis_report") is None:
            await agent_log.log_event("supervisor", "DECISION",
                "Chefe aprovou → rodando Analysis Squad (DataForSEO)")
            result = {
                "current_phase": "analyzing",
                "supervisor_notes": "Aprovado. Rodando análise de conteúdo (DataForSEO) antes de publicar.",
                "messages": [{"role": "supervisor", "content": "Aprovado. Analisando conteúdo via DataForSEO antes de publicar."}],
            }
            await agent_log.node_success("supervisor", "Fase: analyzing → Analyzer")
            return result

        # Analysis done → publish
        await agent_log.log_event("supervisor", "DECISION", "Análise completa → publicando")
        result = {
            "current_phase": "publishing",
            "supervisor_notes": "Análise completa. Publicando...",
            "messages": [{"role": "supervisor", "content": "Análise OK. Enviando ao Publicador."}],
        }
        await agent_log.node_success("supervisor", "Fase: publishing → Publisher")
        return result

    # Done
    url = state.get("published_url", "N/A")

    # If published but not ingested yet, continue to ingesting
    if url != "N/A" and current_phase == "ingesting":
        return {
            "current_phase": "ingesting",
            "supervisor_notes": "Artigo publicado. Iniciando ingestão no banco de conhecimento...",
        }

    await agent_log.log_event("supervisor", "DECISION", f"Pipeline completo: {url}")
    result = {
        "current_phase": "done",
        "supervisor_notes": f"Artigo publicado em {url}.",
        "messages": [{"role": "supervisor", "content": f"✅ Publicado: {url}"}],
    }

    await agent_log.node_success("supervisor", f"Pipeline completo: {url}")
    return result
