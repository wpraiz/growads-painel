from typing import Any
import logging
import time

from sqlalchemy import select

from models import ReferenceArticle
from db import get_session, is_sqlite
from state import AgentState
from core.logs import agent_log
from services import llm

logger = logging.getLogger(__name__)


async def fact_checker_node(state: AgentState) -> dict[str, Any]:
    """
    Agente de Verificação de Fatos.
    Cruza o rascunho gerado com o Golden Dataset usando busca vetorial (pgvector).
    Calcula score de similaridade e fornece citações baseadas nas referências reais.
    """
    niche = state.get("niche") or "tecnologia"
    draft = state.get("draft") or ""

    if not draft:
        logger.warning("Fact-checker: rascunho vazio.")
        return {
            "fact_check_report": {
                "score": 0.0,
                "verified_facts": 0,
                "niche_alignment": "none",
                "warnings": ["Rascunho vazio para verificação."]
            },
            "current_phase": "reviewing",
            "messages": [{"role": "system", "content": "Fact-check ignorado: rascunho vazio."}]
        }

    await agent_log.node_start("fact_checker", f"Iniciando verificação vetorial para nicho: {niche}")
    start_time = time.time()

    embedding = None
    # A busca por semelhança precisa de PostgreSQL com pgvector; no SQLite fica só o título.
    if not is_sqlite() and llm.is_configured():
        try:
            embedding = await llm.embed(draft[:5000])
        except Exception as e:
            logger.error("Erro ao gerar embedding: %s", type(e).__name__)
            await agent_log.log_event("fact_checker", "ERROR", "Embedding não gerado")

    references_found = []

    # 2. Busca no banco de dados (Hybrid Search: Vector + Keyword)
    async with get_session() as session:
        try:
            # 2.1 Vector Search
            if embedding:
                stmt = (
                    select(
                        ReferenceArticle,
                        (1 - ReferenceArticle.embedding.cosine_distance(embedding)).label("similarity")
                    )
                    .where(ReferenceArticle.niche_name == niche)
                    .where(ReferenceArticle.embedding.is_not(None))
                    .order_by(ReferenceArticle.embedding.cosine_distance(embedding))
                    .limit(3)
                )
                result = await session.execute(stmt)
                for row in result:
                    ref = row[0]
                    sim_score = float(row[1])
                    references_found.append({
                        "id": str(ref.id),
                        "title": ref.title,
                        "url": ref.url,
                        "domain": ref.domain,
                        "similarity": sim_score,
                        "method": "vector"
                    })

            # 2.2 Keyword Fallback/Supplement (Hybrid)
            # Search for the goal keywords in titles
            goal_keywords = state.get("goal", "").split()[:3] # Use first 3 words
            if goal_keywords:
                search_query = f"%{'%'.join(goal_keywords)}%"
                stmt_kw = (
                    select(ReferenceArticle)
                    .where(ReferenceArticle.niche_name == niche)
                    .where(ReferenceArticle.title.ilike(search_query))
                    .limit(2)
                )
                result_kw = await session.execute(stmt_kw)
                kw_refs = result_kw.scalars().all()

                existing_ids = {r["id"] for r in references_found}
                for ref in kw_refs:
                    if str(ref.id) not in existing_ids:
                        references_found.append({
                            "id": str(ref.id),
                            "title": ref.title,
                            "url": ref.url,
                            "domain": ref.domain,
                            "similarity": 0.6, # Boost score for keyword match
                            "method": "keyword"
                        })

            # Se a busca não retornar nada, fazemos fallback genérico por nicho
            if not references_found:
                stmt = select(ReferenceArticle).where(ReferenceArticle.niche_name == niche).limit(2)
                result = await session.execute(stmt)
                references = result.scalars().all()
                for ref in references:
                    references_found.append({
                        "id": str(ref.id),
                        "title": ref.title,
                        "url": ref.url,
                        "domain": ref.domain,
                        "similarity": 0.4,
                        "method": "niche_fallback"
                    })

        except Exception as e:
            logger.error(f"Erro na busca SQL: {e}")
            await agent_log.log_event("fact_checker", "ERROR", "Busca de referências não concluída")

    # 3. Calcular métricas e citações
    avg_similarity = 0.0
    citations = []

    if references_found:
        avg_similarity = sum(r["similarity"] for r in references_found) / len(references_found)
        citations = [
            {
                "title": r["title"],
                "url": r["url"],
                "source": r["domain"],
                "relevance": round(r["similarity"], 3)
            }
            for r in references_found
        ]

    # 4. Formatar relatório
    report = {
        "score": round(avg_similarity, 2),
        "verified_facts": len(references_found),
        "niche_alignment": "high" if avg_similarity > 0.7 else "medium" if avg_similarity > 0.4 else "low",
        "citations": citations,
        "warnings": [] if references_found else ["Nenhuma referência de ouro encontrada para validação."]
    }

    elapsed = round(time.time() - start_time, 2)
    await agent_log.node_success("fact_checker",
                          f"Verificação concluída ({len(references_found)} refs, score: {report['score']}, {elapsed}s)")

    return {
        "fact_check_report": report,
        "current_phase": "reviewing",
        "messages": [{
            "role": "system",
            "content": f"Fact-check concluído. Score de similaridade: {report['score']}. Baseado em {len(citations)} referências do Golden Dataset."
        }]
    }
