"""Geração em etapa longa, SEO e atualização do post, senha guardada e banco local."""

import asyncio
import json
import stat

import pytest

from conftest import parse_sse

pytestmark = pytest.mark.anyio

TOPIC = "Jardinagem em apartamento"
MASK = "••••••••"


async def _connect(client, wordpress, url=None, user=None, password=None):
    return await client.post("/api/v1/settings/wp-credentials", json={
        "wp_url": url or wordpress.url,
        "wp_user": user or wordpress.user,
        "wp_app_password": password or wordpress.password,
    })


def _slow_pipeline(monkeypatch, seconds: float, error: Exception | None = None):
    """Uma etapa demorada antes de cada nó do pipeline de verdade."""
    from routers import agents

    real = agents._run_pipeline

    async def slow(state):
        await asyncio.sleep(seconds)
        if error:
            raise error
        async for item in real(state):
            yield item

    monkeypatch.setattr(agents, "_run_pipeline", slow)
    monkeypatch.setattr(agents, "PING_SECONDS", 0.02)


async def _placeholder(client) -> str:
    created = await client.post("/api/v1/articles", json={"title": TOPIC, "generation_status": "generating"})
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def _finish_jobs():
    from routers import agents

    await asyncio.gather(*list(agents._background))


# ─── Geração ────────────────────────────────────────────────────

async def test_slow_step_sends_heartbeats_and_still_completes(client, owner, monkeypatch):
    _slow_pipeline(monkeypatch, 0.15)
    response = await client.post("/api/v1/articles/generate", json={"topic": TOPIC})
    assert response.text.count(": ping\n\n") >= 3
    events = parse_sse(response.text)
    assert events[0][0] == "phase_update" and events[-1][0] == "complete"


async def test_article_is_saved_even_if_the_browser_leaves(client, owner, monkeypatch):
    from routers import agents
    from schemas import ArticleRequest

    article_id = await _placeholder(client)
    _slow_pipeline(monkeypatch, 0.1)
    request = ArticleRequest(topic=TOPIC)
    stream = agents._stream_queue(agents._start_stream_job(request, owner["user"]["id"]))
    assert "Pipeline iniciado" in await anext(stream)
    await stream.aclose()  # o navegador foi embora
    await _finish_jobs()

    article = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert article["generation_status"] == "generated" and article["html_content"]


async def test_generation_that_stops_marks_the_placeholder(client, owner, monkeypatch):
    article_id = await _placeholder(client)
    _slow_pipeline(monkeypatch, 0, error=RuntimeError("sem modelo"))
    response = await client.post("/api/v1/articles/generate", json={"topic": TOPIC})
    assert parse_sse(response.text)[-1][0] == "error"
    article = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert article["generation_status"] == "failed" and article["error_message"]


async def test_sources_and_brief_reach_the_article(client, owner):
    article_id = await _placeholder(client)
    response = await client.post("/api/v1/articles/generate", json={"topic": TOPIC})
    done = parse_sse(response.text)[-1][1]["data"]
    article = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert article["article_outline"]["sections"]
    assert article["research_data"]["query"] and article["keyword_brief"]
    for field in ("research_data", "keyword_brief", "article_outline"):
        assert done[field] == article[field]


async def test_seo_fields_are_kept_in_the_article(client, owner):
    article_id = await _placeholder(client)
    seo = {"seo": {"title": "Título", "slug": "meu-slug", "description": "Resumo"}}
    await client.patch(f"/api/v1/articles/{article_id}", json={"metadata": seo})
    assert (await client.get(f"/api/v1/articles/{article_id}")).json()["metadata"] == seo


# ─── Publicação ─────────────────────────────────────────────────

async def _publish(client, **extra):
    body = {"title": TOPIC, "content": "<p>texto</p>", "slug": "horta", **extra}
    return await client.post("/api/v1/publish", json=body)


async def test_publishing_again_updates_the_same_post(client, owner, wordpress):
    await _connect(client, wordpress)
    first = (await _publish(client, seo_title="Título SEO", seo_desc="Descrição SEO")).json()
    assert wordpress.posts[0]["seo_title"] == "Título SEO" and wordpress.posts[0]["seo_desc"] == "Descrição SEO"
    assert first["site_url"] == wordpress.url

    again = {"wp_post_id": first["post_id"], "wp_site": first["site_url"]}
    second = await _publish(client, status="publish", slug="", seo_desc="Outra", content="<p>novo</p>", **again)
    assert second.status_code == 200, second.text
    assert second.json()["post_id"] == first["post_id"] and second.json()["warnings"] == []
    assert len(wordpress.posts) == 1
    post = wordpress.store[first["post_id"]]
    assert post["status"] == "publish" and post["content"] == "<p>novo</p>" and post["seo_desc"] == "Outra"
    assert post["slug"] == "horta"  # sem slug no envio, o endereço não muda
    assert sum(r["path"] == "/wp-json/wp/v2/media" for r in wordpress.requests) == 1  # capa mantida

    # Um envio de rascunho não tira do ar o que já está publicado.
    down = await _publish(client, status="draft", content="<p>rascunho</p>", **again)
    assert down.status_code == 409 and down.json()["detail"]["code"] == "WP_POST_IS_LIVE"
    assert wordpress.store[first["post_id"]]["content"] == "<p>novo</p>"


async def test_deleted_post_or_other_site_creates_a_new_one(client, owner, wordpress):
    await _connect(client, wordpress)
    first = (await _publish(client, generate_image=False)).json()

    other = await _publish(client, generate_image=False, wp_post_id=first["post_id"], wp_site="http://outro.example.com")
    assert other.json()["post_id"] == 2  # o número de outro site não vale neste

    wordpress.store.clear()
    gone = await _publish(client, generate_image=False, wp_post_id=first["post_id"], wp_site=wordpress.url)
    assert gone.json()["post_id"] == 3 and len(wordpress.posts) == 3


async def test_update_without_the_plugin_uses_the_wordpress_api_and_warns(client, owner, wordpress):
    wordpress.plugin = False
    await _connect(client, wordpress)
    first = (await _publish(client, generate_image=False, seo_title="T")).json()
    assert "plugin" in first["warnings"][0]
    second = (await _publish(
        client, generate_image=False, content="<p>b</p>", seo_desc="D",
        wp_post_id=first["post_id"], wp_site=wordpress.url,
    )).json()
    assert second["via"] == "wordpress_rest" and second["post_id"] == first["post_id"]
    assert "SEO" in second["warnings"][0] and len(wordpress.posts) == 1
    assert wordpress.store[first["post_id"]]["content"] == "<p>b</p>"


# ─── Senha guardada ─────────────────────────────────────────────

async def test_saved_password_does_not_follow_a_new_address(client, owner, wordpress):
    assert (await _connect(client, wordpress)).status_code == 200
    assert (await _connect(client, wordpress, url=wordpress.url + "/", password=MASK)).status_code == 200
    for change in ({"url": "http://localhost:9"}, {"user": "outra"}):
        response = await _connect(client, wordpress, password=MASK, **change)
        assert response.status_code == 400 and response.json()["detail"]["code"] == "WP_PASSWORD_REQUIRED"
    assert (await client.get("/api/v1/settings/wp-credentials")).json()["wp_user"] == wordpress.user


async def test_workspace_password_does_not_follow_a_new_address(client, owner, wordpress):
    created = (await client.post("/api/v1/workspaces", json={
        "name": "Site", "wp_url": wordpress.url, "wp_user": wordpress.user, "wp_app_password": wordpress.password,
    })).json()
    path = f"/api/v1/workspaces/{created['id']}"
    assert (await client.put(path, json={"wp_url": wordpress.url, "wp_app_password": MASK})).status_code == 200
    for body in ({"wp_url": "http://localhost:9", "wp_app_password": MASK}, {"wp_user": "outra"}):
        assert (await client.put(path, json=body)).status_code == 400, json.dumps(body)
    moved = {"wp_url": "http://localhost:9", "wp_app_password": "nova"}
    assert (await client.put(path, json=moved)).status_code == 200


# ─── Máquina ────────────────────────────────────────────────────

def test_database_is_private(tmp_path, settings_env):
    from db import _make_private

    settings_env(DATA_DIR=str(tmp_path / "dados"))
    path = tmp_path / "dados" / "growads.db"
    _make_private(path)
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path.chmod(0o644)  # banco criado por versão anterior
    _make_private(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


# ─── Agendado que vai ao ar agora ───────────────────────────────

@pytest.mark.parametrize("plugin", [True, False])
async def test_publish_now_takes_a_scheduled_post_live(client, owner, wordpress, plugin):
    wordpress.plugin = plugin
    await _connect(client, wordpress)
    first = (await _publish(client, status="future", scheduled_date="2099-01-01T10:00", generate_image=False)).json()
    assert first["status"] == "future" and wordpress.store[first["post_id"]]["status"] == "future"

    again = {"wp_post_id": first["post_id"], "wp_site": first["site_url"], "generate_image": False}
    second = await _publish(client, status="publish", **again)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "publish"
    post = wordpress.store[first["post_id"]]
    assert post["status"] == "publish" and post["date"].endswith("+00:00")


async def test_update_answers_with_the_status_wordpress_kept(client, owner, wordpress):
    await _connect(client, wordpress)
    first = (await _publish(client, status="future", scheduled_date="2099-01-01T10:00", generate_image=False)).json()
    wordpress.ignore_date = True
    second = await _publish(
        client, status="publish", wp_post_id=first["post_id"], wp_site=first["site_url"], generate_image=False,
    )
    assert second.json()["status"] == "future"  # a tela não diz "Publicado" do que segue agendado


async def test_draft_does_not_cancel_a_scheduled_post(client, owner, wordpress):
    await _connect(client, wordpress)
    first = (await _publish(client, status="future", scheduled_date="2099-01-01T10:00", generate_image=False)).json()
    again = {"wp_post_id": first["post_id"], "wp_site": first["site_url"], "generate_image": False}

    draft = await _publish(client, status="draft", content="<p>rascunho</p>", **again)
    assert draft.status_code == 409 and draft.json()["detail"]["code"] == "WP_POST_IS_SCHEDULED"
    post = wordpress.store[first["post_id"]]
    assert post["status"] == "future" and post["content"] == "<p>texto</p>"

    # Agendar de novo atualiza o texto e mantém o post agendado.
    kept = await _publish(client, status="future", scheduled_date="2099-02-01T10:00", content="<p>novo</p>", **again)
    assert kept.status_code == 200, kept.text
    post = wordpress.store[first["post_id"]]
    assert post["status"] == "future" and post["content"] == "<p>novo</p>" and len(wordpress.posts) == 1


async def test_updating_a_live_post_publishes_nothing_that_is_not_live(client, owner, wordpress):
    """
    "Atualizar no site" vale para o post que o painel deixou no ar (`wp_status`). Se ele não
    está mais no ar no site conectado, nada é publicado sem a pessoa escolher de novo.
    """
    await _connect(client, wordpress)
    live = (await _publish(client, status="publish", generate_image=False)).json()
    update = {"wp_post_id": live["post_id"], "status": "publish", "content": "<p>novo</p>", "generate_image": False}
    here = {**update, "wp_site": live["site_url"]}

    # O post ficou em outro site: não nasce um post no ar no site conectado.
    elsewhere = await _publish(client, wp_site="https://outro.exemplo.com", wp_status="publish", **update)
    assert elsewhere.status_code == 409 and elsewhere.json()["detail"]["code"] == "WP_POST_NOT_LIVE"
    assert len(wordpress.posts) == 1

    # Voltou a rascunho no WordPress: não é publicado de novo sozinho.
    wordpress.store[live["post_id"]]["status"] = "draft"
    reverted = await _publish(client, wp_status="publish", **here)
    assert reverted.status_code == 409 and reverted.json()["detail"]["code"] == "WP_POST_NOT_LIVE"
    post = wordpress.store[live["post_id"]]
    assert post["status"] == "draft" and post["content"] == "<p>texto</p>"

    # A pessoa escolhe publicar (o painel já não afirma que está no ar): publica o mesmo post.
    chosen = await _publish(client, **here)
    assert chosen.status_code == 200, chosen.text
    assert wordpress.store[live["post_id"]]["status"] == "publish" and len(wordpress.posts) == 1

    # No ar de verdade: atualiza.
    updated = await _publish(client, wp_status="publish", **{**here, "content": "<p>mais novo</p>"})
    assert updated.status_code == 200, updated.text
    assert wordpress.store[live["post_id"]]["content"] == "<p>mais novo</p>" and len(wordpress.posts) == 1


async def _new_article(client) -> str:
    created = await client.post("/api/v1/articles", json={"title": TOPIC})
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def test_a_tab_that_does_not_know_the_post_updates_it(client, owner, wordpress):
    """
    O painel manda o artigo de origem. Uma aba aberta antes do primeiro envio não sabe do post:
    a API confere o que o artigo já tem e atualiza o mesmo post, em vez de criar outro.
    """
    from db import get_session
    from models import Article

    await _connect(client, wordpress)
    article_id = await _new_article(client)
    first = (await _publish(client, article_id=article_id, generate_image=False)).json()
    assert first["updated"] is False  # post criado agora

    # A API guarda o post no artigo na hora, sem depender do navegador.
    saved = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert saved["wp_post_id"] == first["post_id"]
    assert saved["metadata"]["wpSite"] == wordpress.url and saved["metadata"]["wpStatus"] == "draft"

    stale = await _publish(client, article_id=article_id, content="<p>da outra aba</p>", generate_image=False)
    assert stale.status_code == 200, stale.text
    assert stale.json()["post_id"] == first["post_id"] and len(wordpress.posts) == 1
    assert stale.json()["updated"] is True  # a tela diz "atualizado", e não "criado"
    assert wordpress.store[first["post_id"]]["content"] == "<p>da outra aba</p>"
    assert any("mesmo post" in warning for warning in stale.json()["warnings"])

    # O post foi para a lixeira e outra aba criou um novo: a aba que lembra do antigo atualiza o novo.
    wordpress.store[first["post_id"]]["status"] = "trash"
    replaced = (await _publish(client, article_id=article_id, generate_image=False)).json()
    assert replaced["post_id"] != first["post_id"] and len(wordpress.posts) == 2
    old = {"wp_post_id": first["post_id"], "wp_site": wordpress.url}
    behind = await _publish(client, article_id=article_id, content="<p>aba antiga</p>", generate_image=False, **old)
    assert behind.status_code == 200, behind.text
    assert behind.json()["post_id"] == replaced["post_id"] and len(wordpress.posts) == 2
    assert wordpress.store[replaced["post_id"]]["content"] == "<p>aba antiga</p>"

    # Artigo de outra pessoa, ou que a API não conhece, não empresta post nem é alterado.
    async with get_session() as db:
        db.add(Article(id="alheio", user_id="outra-pessoa", title="Deles", wp_post_id=first["post_id"],
                       metadata_={"wpSite": wordpress.url}))
    for other in ("alheio", "nao-existe"):
        sent = await _publish(client, article_id=other, generate_image=False)
        assert sent.status_code == 200 and sent.json()["post_id"] != first["post_id"], other
    async with get_session() as db:
        assert (await db.get(Article, "alheio")).wp_post_id == first["post_id"]
    assert len(wordpress.posts) == 4


async def test_two_sends_of_the_same_article_at_once_make_one_post(client, owner, wordpress):
    await _connect(client, wordpress)
    article_id = await _new_article(client)
    both = await asyncio.gather(*[
        _publish(client, article_id=article_id, content=f"<p>aba {n}</p>", generate_image=False) for n in (1, 2)
    ])
    assert [r.status_code for r in both] == [200, 200], [r.text for r in both]
    assert len(wordpress.posts) == 1
    assert both[0].json()["post_id"] == both[1].json()["post_id"]


# ─── Gerar de novo ──────────────────────────────────────────────

async def _articles(client) -> list[dict]:
    return (await client.get("/api/v1/articles")).json()


async def test_generating_again_keeps_a_single_article(client, owner):
    article_id = await _placeholder(client)
    body = {"topic": TOPIC, "article_id": article_id}
    first = parse_sse((await client.post("/api/v1/articles/generate", json=body)).text)[-1][1]["data"]
    assert first["article_id"] == article_id
    cover = (await _articles(client))[0]["image_url"]

    # "Regerar": o tema agora é o título do artigo pronto, que já tem texto.
    body["topic"] = (await _articles(client))[0]["title"]
    second = parse_sse((await client.post("/api/v1/articles/generate", json=body)).text)[-1][1]["data"]
    assert second["article_id"] == article_id
    saved = await _articles(client)
    assert len(saved) == 1 and saved[0]["image_url"] == cover


async def test_regeneration_that_stops_marks_the_article_itself(client, owner, monkeypatch):
    created = await client.post("/api/v1/articles", json={"title": "Pronto", "html_content": "<p>texto</p>"})
    article_id = created.json()["id"]
    _slow_pipeline(monkeypatch, 0, error=RuntimeError("sem modelo"))
    await client.post("/api/v1/articles/generate", json={"topic": "Pronto", "article_id": article_id})
    article = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert article["generation_status"] == "failed" and article["html_content"] == "<p>texto</p>"


async def test_article_of_another_person_is_never_overwritten(client, owner):
    from db import get_session
    from models import Article

    async with get_session() as db:
        db.add(Article(id="alheio", user_id="outra-pessoa", title="Deles", html_content="<p>deles</p>"))
    events = parse_sse((await client.post(
        "/api/v1/articles/generate", json={"topic": TOPIC, "article_id": "alheio"},
    )).text)
    assert events[-1][1]["data"]["article_id"] != "alheio"
    async with get_session() as db:
        assert (await db.get(Article, "alheio")).html_content == "<p>deles</p>"


# ─── Lote sem navegador ─────────────────────────────────────────

async def test_bulk_saves_the_text_without_the_browser(client, owner):
    article_id = await _placeholder(client)
    started = await client.post("/api/v1/articles/generate/bulk", json=[{"topic": TOPIC, "article_id": article_id}])
    task_id = started.json()["tasks"][0]["task_id"]
    queued = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert queued["generation_status"] in ("generating", "generated")
    await _finish_jobs()

    saved = await _articles(client)
    assert [a["id"] for a in saved] == [article_id]
    assert saved[0]["generation_status"] == "generated" and saved[0]["html_content"]
    assert saved[0]["article_outline"] and saved[0]["async_task_id"] is None
    task = (await client.get(f"/api/v1/articles/tasks/{task_id}")).json()
    assert task["result"]["article_id"] == article_id
    assert (await client.get("/api/v1/articles/tasks")).json()[0]["phase"]


async def test_bulk_that_stops_marks_the_article(client, owner, monkeypatch):
    article_id = await _placeholder(client)
    _slow_pipeline(monkeypatch, 0, error=RuntimeError("sem modelo"))
    await client.post("/api/v1/articles/generate/bulk", json=[{"topic": TOPIC, "article_id": article_id}])
    await _finish_jobs()
    article = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert article["generation_status"] == "failed" and article["error_message"]


async def test_task_the_api_no_longer_knows_is_closed_when_listing(client, owner):
    lost = {"title": "Perdido", "generation_status": "generating", "async_task_id": "tarefa-de-antes"}
    live = {"title": "Pelo navegador", "generation_status": "generating"}
    for body in (lost, live):
        assert (await client.post("/api/v1/articles", json=body)).status_code == 201
    found = {a["title"]: a for a in await _articles(client)}
    assert found["Perdido"]["generation_status"] == "failed" and found["Perdido"]["error_message"]
    assert found["Pelo navegador"]["generation_status"] == "generating"  # geração sem tarefa segue como está


# ─── Vagas de geração ───────────────────────────────────────────

async def test_every_generation_route_waits_for_a_slot(client, owner, monkeypatch, settings_env):
    from routers import agents

    settings_env(MAX_CONCURRENT_GENERATIONS="1")
    monkeypatch.setattr(agents, "_semaphore", None)
    real = agents._run_pipeline
    running = {"now": 0, "most": 0, "total": 0}

    async def counted(state):
        running["now"] += 1
        running["total"] += 1
        running["most"] = max(running["most"], running["now"])
        try:
            await asyncio.sleep(0.05)
            async for item in real(state):
                yield item
        finally:
            running["now"] -= 1

    monkeypatch.setattr(agents, "_run_pipeline", counted)
    body = {"topic": TOPIC}
    await asyncio.gather(
        client.post("/api/v1/articles/generate", json=body),
        client.post("/api/v1/articles/generate", json=body),
        client.post("/api/v1/articles/generate/sync", json=body),
        client.post("/api/v1/articles/generate/async", json=body),
        client.post("/api/v1/articles/generate/bulk", json=[body]),
    )
    await _finish_jobs()
    assert running["total"] == 5 and running["most"] == 1


# ─── Limite geral e origem ──────────────────────────────────────

@pytest.mark.parametrize("path", ["/", "/api/v1/health", "/api/v1/auth/status", "/api/v1/articles"])
async def test_general_limit_reaches_every_route(client, owner, settings_env, path):
    from rate_limit import limiter

    settings_env(RATE_LIMIT_DEFAULT="5/minute")
    limiter.reset()
    codes = [(await client.get(path)).status_code for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2
    blocked = await client.get(path)
    assert blocked.json()["detail"]["code"] == "RATE_LIMITED" and int(blocked.headers["Retry-After"]) > 0


async def test_general_limit_is_one_count_per_origin(client, owner, settings_env):
    from rate_limit import limiter

    settings_env(RATE_LIMIT_DEFAULT="4/minute")
    limiter.reset()
    del client.headers["Authorization"]
    paths = ["/api/v1/articles", "/api/v1/articles/a", "/api/v1/articles/b", "/api/v1/auth/status",
             "/api/v1/articles/c", "/nao-existe"]
    codes = [(await client.get(p, headers={"X-Forwarded-For": f"203.0.113.{n}"})).status_code
             for n, p in enumerate(paths)]
    assert codes == [401, 401, 401, 200, 429, 429]


# ─── A capa que o editor mostra ─────────────────────────────────

def _media(wordpress) -> list[bytes]:
    return [r["body"] for r in wordpress.requests if r["path"] == "/wp-json/wp/v2/media"]


async def _cover(content: bytes) -> str:
    from services.storage import upload_image

    return await upload_image(content, "capa.png")


async def test_the_cover_in_the_editor_is_the_one_published(client, owner, wordpress):
    await _connect(client, wordpress)
    first_cover = await _cover(b"capa-um")
    first = (await _publish(client, image_url=first_cover, wp_image_url="")).json()
    assert _media(wordpress) == [b"capa-um"]  # nenhuma outra imagem foi gerada
    assert first["image_url"] == first_cover and first["wp_image_url"] == first_cover

    again = {"wp_post_id": first["post_id"], "wp_site": first["site_url"]}
    same = (await _publish(client, image_url=first_cover, wp_image_url=first_cover, **again)).json()
    assert len(_media(wordpress)) == 1 and same["wp_image_url"] == ""

    second_cover = await _cover(b"capa-dois")
    changed = (await _publish(client, image_url=second_cover, wp_image_url=first_cover, **again)).json()
    assert _media(wordpress) == [b"capa-um", b"capa-dois"] and changed["wp_image_url"] == second_cover
    assert wordpress.store[first["post_id"]]["featured_media"] == 77

    # sem saber o que já foi, a capa do post fica
    await _publish(client, image_url=first_cover, **again)
    assert len(_media(wordpress)) == 2


async def test_a_cover_made_after_the_first_send_reaches_the_post(client, owner, wordpress):
    await _connect(client, wordpress)
    first = (await _publish(client, generate_image=False)).json()
    wordpress.store[first["post_id"]]["featured_media"] = 5
    cover = await _cover(b"capa-nova")
    await _publish(client, image_url=cover, wp_image_url="", wp_post_id=first["post_id"], wp_site=first["site_url"])
    assert _media(wordpress) == [b"capa-nova"]


async def test_a_tab_that_does_not_know_the_post_learns_its_cover(client, owner, wordpress):
    """A aba que não sabia do post também não sabe da capa que ele já recebeu: a API guarda e responde com ela."""
    await _connect(client, wordpress)
    article_id = await _new_article(client)
    cover = await _cover(b"capa-um")
    first = (await _publish(client, article_id=article_id, image_url=cover, wp_image_url="")).json()
    assert first["wp_image_url"] == cover
    saved = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert saved["metadata"]["wpImage"] == cover

    stale = (await _publish(client, article_id=article_id, generate_image=False)).json()
    assert stale["post_id"] == first["post_id"] and stale["wp_image_url"] == cover
    assert _media(wordpress) == [b"capa-um"]  # a capa do post ficou, sem novo envio

    # Post novo sem capa: o registro diz "nenhuma", e não a capa do post anterior.
    wordpress.store.clear()
    fresh = (await _publish(client, article_id=article_id, generate_image=False)).json()
    assert fresh["post_id"] != first["post_id"] and fresh["wp_image_url"] == ""
    saved = (await client.get(f"/api/v1/articles/{article_id}")).json()
    assert saved["wp_post_id"] == fresh["post_id"] and saved["metadata"]["wpImage"] == ""


# Os endereços entram nas URLs por variável: a varredura lê "http://..." como domínio citado.
METADATA = "169.254.169.254"
LAN = "192.168.0.10"


@pytest.mark.parametrize("address", [
    "http://127.0.0.1:4632/api/v1/files/sumiu-0000.png",
    f"http://{METADATA}/latest/meta-data/",
])
async def test_cover_that_is_not_stored_here_is_never_fetched(client, owner, wordpress, address):
    await _connect(client, wordpress)
    body = (await _publish(client, image_url=address, generate_image=False)).json()
    assert _media(wordpress) == [] and body["wp_image_url"] == ""
    assert "A capa do painel não foi encontrada" in body["warnings"][0]


# ─── Artigo sem texto não vai ao ar ─────────────────────────────

@pytest.mark.parametrize("content", ["<p></p>", "<p> </p><h2></h2>", "<p>&nbsp;</p>", "<!-- nada -->"])
async def test_article_without_text_is_not_published(client, owner, wordpress, content):
    await _connect(client, wordpress)
    before = len(wordpress.requests)
    response = await _publish(client, content=content, status="publish")
    assert response.status_code == 422 and response.json()["detail"]["code"] == "EMPTY_CONTENT"
    assert "sem texto" in response.json()["detail"]["error"]
    assert len(wordpress.requests) == before and wordpress.posts == []


# ─── Geração por SSE acompanhada depois de recarregar ───────────

async def _article(client, article_id: str) -> dict:
    listed = (await client.get("/api/v1/articles")).json()
    return next(a for a in listed if a["id"] == article_id)


async def _start_stream(client, monkeypatch):
    """Uma geração por SSE parada no meio, como a tela recarregada a encontra."""
    from routers import agents

    real, release = agents._run_pipeline, asyncio.Event()

    async def held(state):
        await release.wait()
        async for step in real(state):
            yield step

    monkeypatch.setattr(agents, "_run_pipeline", held)
    created = await client.post("/api/v1/articles", json={"title": TOPIC})
    article_id = created.json()["id"]
    request = asyncio.create_task(
        client.post("/api/v1/articles/generate", json={"topic": TOPIC, "article_id": article_id})
    )
    async with asyncio.timeout(10):
        while not (await _article(client, article_id))["async_task_id"]:
            await asyncio.sleep(0.02)
    return article_id, request, release


async def test_stream_generation_is_a_task_on_the_article(client, owner, monkeypatch):
    article_id, request, release = await _start_stream(client, monkeypatch)
    article = await _article(client, article_id)
    assert article["generation_status"] == "generating"
    tasks = {t["task_id"]: t["status"] for t in (await client.get("/api/v1/articles/tasks")).json()}
    assert tasks[article["async_task_id"]] in ("pending", "running")
    release.set()
    done = parse_sse((await request).text)[-1][1]["data"]
    finished = (await client.get(f"/api/v1/articles/tasks/{article['async_task_id']}")).json()
    assert finished["status"] == "done" and finished["result"]["image_url"] == done["image_url"]
    assert (await _article(client, article_id))["async_task_id"] is None


async def test_restarting_the_api_closes_a_stream_generation(client, owner, monkeypatch):
    from taskstore import task_store

    article_id, request, release = await _start_stream(client, monkeypatch)
    task_store._tasks.clear()  # o que a API reiniciada sabe
    article = await _article(client, article_id)
    assert article["generation_status"] == "failed" and "interrompida" in article["error_message"]
    release.set()
    await request


async def test_generating_without_a_task_does_not_last_forever(client, owner):
    from datetime import datetime, timedelta, timezone

    from db import get_session
    from models import Article

    article_id = await _placeholder(client)
    assert (await _article(client, article_id))["generation_status"] == "generating"  # o pedido pode estar chegando
    async with get_session() as db:
        (await db.get(Article, article_id)).updated_at = datetime.now(timezone.utc) - timedelta(minutes=3)
    assert (await _article(client, article_id))["generation_status"] == "failed"


async def test_full_task_list_keeps_what_is_still_running():
    from taskstore import TaskStore

    store = TaskStore(max_tasks=3)
    await store.create("ativa", "a")
    await store.update_status("ativa", "running")
    await store.create("pronta", "b")
    await store.set_result("pronta", {})
    for number in range(4):
        await store.create(f"nova-{number}", "c")
    assert await store.get("ativa") and await store.get("pronta") is None
    assert len(store._tasks) == 5  # todas ativas: passa do limite


# ─── A senha de aplicativo exige https em endereço público ──────

PUBLIC = "93.184.216.34"


async def test_password_never_goes_in_plain_http_to_a_public_address(client, owner):
    # o conftest barra qualquer conexão para fora: a recusa vem antes de conectar
    for path, body in (
        ("/api/v1/settings/wp-credentials", {}),
        ("/api/v1/wordpress/test", {}),
    ):
        response = await client.post(path, json={
            "wp_url": f"http://{PUBLIC}", "wp_user": "a", "wp_app_password": "b", **body,
        })
        assert response.status_code == 400, response.text
        assert response.json()["detail"]["code"] == "WP_HTTP_INSECURE"
        assert "https://" in response.json()["detail"]["error"]


async def test_password_over_http_only_on_internal_addresses(settings_env):
    from services.url_validation import BlockedAddress, require_secure

    require_secure(f"https://{PUBLIC}")
    require_secure("http://127.0.0.1:8080")
    require_secure(f"http://{LAN}")
    with pytest.raises(BlockedAddress):
        require_secure(f"http://{PUBLIC}")
    settings_env(ALLOW_PRIVATE_SITES="0")
    with pytest.raises(BlockedAddress):
        require_secure("http://127.0.0.1:8080")
