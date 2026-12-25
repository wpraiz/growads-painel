"""
Nó publicador: envia o rascunho ao WordPress da pessoa, sempre como rascunho.
"""

import time
from html import escape

from state import AgentState
from core.logs import agent_log
from services.wordpress import WordPressClient, WordPressError


async def publisher_node(state: AgentState) -> dict:
    """Cria o rascunho no site e devolve o endereço dele."""
    goal = state.get("goal", "")
    draft = state.get("draft", "")
    seo_meta = state.get("seo_meta", {})

    if not draft:
        await agent_log.node_error("publisher", "No draft to publish")
        return {
            "published_url": None,
            "messages": [{
                "role": "publisher",
                "content": "Erro: Nenhum rascunho para publicar.",
            }],
        }

    start_time = time.time()

    # ─── Log: START ─────────────────────────────────────────
    await agent_log.node_start("publisher", f"Publicando: {goal}")

    # ─── Phase 4: Automated Attribution ─────────────────────
    # Append sources from fact_check_report if available
    fact_check = state.get("fact_check_report") or {}
    citations = fact_check.get("citations", [])

    if citations:
        attribution_html = "\n\n<hr />\n<h3>Fontes e Referências</h3>\n<ul>\n"
        for cite in citations:
            url, title = escape(str(cite.get("url", ""))), escape(str(cite.get("title", "")))
            source = escape(str(cite.get("source", "Referência")))
            attribution_html += f"  <li><a href='{url}' target='_blank' rel='nofollow'>{title}</a> ({source})</li>\n"
        attribution_html += "</ul>"
        draft += attribution_html
        await agent_log.log_event("publisher", "DECISION", f"Injetadas {len(citations)} atribuições automáticas no rascunho.")

    wp_url = state.get("wp_url") or ""
    wp_user = state.get("wp_username") or ""
    wp_password = state.get("wp_password") or ""
    meta = seo_meta or {}

    try:
        if not (wp_url and wp_user and wp_password):
            raise WordPressError("WordPress não conectado.")
        client = WordPressClient(wp_url, wp_user, wp_password)
        media_id = 0
        if state.get("featured_image_bytes"):
            media = await client.upload_media_full(state.get("featured_image_bytes"), "destaque.png")
            media_id = media["id"]
        result = await client.publish_draft(
            title=meta.get("meta_title") or goal,
            html_content=draft,
            slug=meta.get("slug") or "",
            seo_title=meta.get("meta_title") or "",
            seo_desc=meta.get("meta_description") or "",
            featured_media=media_id,
        )
    except WordPressError as error:
        await agent_log.node_error("publisher", str(error))
        return {
            "published_url": None,
            "current_phase": "done",
            "messages": [{"role": "publisher", "content": f"Não publicado: {error}"}],
        }

    published_url = result["link"] or result["edit_link"]
    elapsed = round(time.time() - start_time, 2)
    await agent_log.node_success("publisher", f"Rascunho criado: post {result['post_id']} ({elapsed}s)")
    return {
        "published_url": published_url,
        "current_phase": "ingesting",
        "messages": [{"role": "publisher", "content": f"Artigo enviado como rascunho: {published_url}"}],
    }
