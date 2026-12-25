"""Do workspace à publicação: WordPress simulado e modelo falso, sem rede externa."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets

import pytest
from sqlalchemy import select

from conftest import parse_sse

pytestmark = pytest.mark.anyio

TOPIC = "Jardinagem em apartamento"


async def _connect(client, wordpress, password=None):
    body = {"wp_url": wordpress.url, "wp_user": wordpress.user, "wp_app_password": password or wordpress.password}
    response = await client.post("/api/v1/settings/wp-credentials", json=body)
    assert response.status_code == 200, response.text
    return body


async def _generate(client, **extra):
    response = await client.post("/api/v1/articles/generate", json={"topic": TOPIC, **extra})
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


async def _rows(model):
    from db import get_session

    async with get_session() as db:
        return (await db.execute(select(model))).scalars().all()


# ─── Workspace ──────────────────────────────────────────────────

async def test_workspace_lifecycle_keeps_the_password_encrypted(client, owner, wordpress):
    from models import Workspace
    import crypto

    created = await client.post("/api/v1/workspaces", json={
        "name": "Meu site", "wp_url": wordpress.url + "/", "wp_user": wordpress.user,
        "wp_app_password": wordpress.password, "tone": ["Direto"],
    })
    assert created.status_code == 200, created.text
    workspace = created.json()
    assert workspace["is_default"] is True and workspace["tone"] == ["Direto"]
    assert workspace["wp_app_password"] == "••••••••"
    stored = (await _rows(Workspace))[0].wp_app_password
    assert wordpress.password not in stored and crypto.decrypt(stored) == wordpress.password

    # A tela devolve a máscara; a senha guardada não muda.
    updated = await client.put(f"/api/v1/workspaces/{workspace['id']}",
                               json={"name": "Outro nome", "wp_app_password": "••••••••"})
    assert updated.status_code == 200 and updated.json()["name"] == "Outro nome"
    assert (await _rows(Workspace))[0].wp_app_password == stored

    assert [w["name"] for w in (await client.get("/api/v1/workspaces")).json()] == ["Outro nome"]
    assert (await client.delete(f"/api/v1/workspaces/{workspace['id']}")).status_code == 200
    assert (await client.get("/api/v1/workspaces")).json() == []
    for bad in (workspace["id"], "nao-e-uuid"):
        assert (await client.delete(f"/api/v1/workspaces/{bad}")).status_code == 404


async def test_only_one_workspace_is_the_default(client, owner):
    first = (await client.post("/api/v1/workspaces", json={"name": "Um"})).json()
    await client.post("/api/v1/workspaces", json={"name": "Dois", "is_default": True})
    defaults = [w["name"] for w in (await client.get("/api/v1/workspaces")).json() if w["is_default"]]
    assert defaults == ["Dois"]
    await client.put(f"/api/v1/workspaces/{first['id']}", json={"is_default": True})
    defaults = [w["name"] for w in (await client.get("/api/v1/workspaces")).json() if w["is_default"]]
    assert defaults == ["Um"]


async def test_missing_cipher_key_explains_how_to_create_one(client, owner, wordpress, settings_env):
    settings_env(FERNET_SECRET_KEY=None)
    for path, body in (
        ("/api/v1/settings/wp-credentials",
         {"wp_url": wordpress.url, "wp_user": "a", "wp_app_password": "b"}),
        ("/api/v1/workspaces", {"name": "x", "wp_app_password": "b"}),
    ):
        response = await client.post(path, json=body)
        assert response.status_code == 503, response.text
        detail = response.json()["detail"]
        assert detail["code"] == "FERNET_NOT_CONFIGURED" and "Fernet.generate_key" in detail["error"]


# ─── Conexão ────────────────────────────────────────────────────

async def test_connection_recognizes_the_plugin(client, owner, wordpress):
    await _connect(client, wordpress)
    result = (await client.post("/api/v1/settings/wp-credentials/test")).json()
    assert result["is_connected"] is True
    assert result["plugin_active"] is True and result["plugin_version"] == "2.2.0"
    assert result["recommend_plugin"] is False
    saved = (await client.get("/api/v1/settings/wp-credentials")).json()
    assert saved["is_connected"] is True and wordpress.password not in json.dumps(saved)


async def test_connection_recommends_the_plugin_when_absent(client, owner, wordpress):
    wordpress.plugin = False
    await _connect(client, wordpress)
    result = (await client.post("/api/v1/settings/wp-credentials/test")).json()
    assert result["is_connected"] is True and result["plugin_active"] is False
    assert result["recommend_plugin"] is True
    assert result["plugin_url"] == "https://wordpress.org/plugins/wpraiz-content-api-tool/"

    checked = (await client.post("/api/v1/onboarding/validate-wp", json={
        "wp_url": wordpress.url, "wp_user": wordpress.user, "wp_password": wordpress.password,
    })).json()
    assert checked["is_wordpress"] and checked["auth_valid"] and checked["recommend_plugin"]


async def test_wrong_application_password(client, owner, wordpress):
    body = await _connect(client, wordpress, password="senha-errada")
    result = (await client.post("/api/v1/settings/wp-credentials/test")).json()
    assert result["is_connected"] is False and "recusados" in result["error"]
    direct = await client.post("/api/v1/wordpress/test", json=body)
    assert direct.status_code == 401 and direct.json()["detail"]["code"] == "WP_AUTH_ERROR"
    published = await client.post("/api/v1/publish", json={"title": "t", "content": "<p>c</p>", "generate_image": False})
    assert published.status_code == 401 and published.json()["detail"]["code"] == "WP_AUTH_ERROR"
    assert wordpress.posts == []


async def test_site_that_redirects_is_reported_without_resending_the_password(client, owner, wordpress):
    wordpress.redirect_to = "http://127.0.0.1:4631/destino"
    response = await client.post("/api/v1/wordpress/test", json={
        "wp_url": wordpress.url, "wp_user": wordpress.user, "wp_app_password": wordpress.password,
    })
    assert response.status_code == 502 and "redireciona" in response.json()["detail"]["error"]


async def test_site_knowledge_lists_published_posts(client, owner, wordpress):
    assert (await client.get("/api/v1/site/knowledge")).json()["total_articles"] == 0
    await _connect(client, wordpress)
    data = (await client.get("/api/v1/site/knowledge")).json()
    assert data["total_articles"] == 1 and data["articles"][0]["title"] == "Post antigo"


# ─── Geração ────────────────────────────────────────────────────

async def test_pipeline_from_start_to_finish(client, owner, wordpress):
    from models import Article

    await _connect(client, wordpress)
    events = await _generate(client)

    kinds = [name for name, _ in events]
    assert kinds[-1] == "complete" and "error" not in kinds
    nodes = [data["data"].get("node") for _, data in events if data["data"].get("node")]
    assert nodes == [
        "supervisor", "pm", "researcher", "outline", "writer", "seo_enricher", "fact_checker", "critic", "supervisor",
    ]
    result = events[-1][1]["data"]
    assert result["word_count"] > 1000
    assert result["score"] >= 7 and result["approved"] is True, result.get("seo_review")
    assert "<h2" in result["draft"] and "application/ld+json" in result["draft"]

    # Mede-se o que o leitor vê: sem marcas e sem o JSON-LD que segue junto no artigo.
    structured = re.findall(r'<script type="application/ld\+json">(.*?)</script>', result["draft"], re.S)
    visible = re.sub(r"<script\b.*?</script>", " ", result["draft"], flags=re.S)
    assert result["word_count"] == len(re.sub(r"<[^>]+>", " ", visible).split())
    # O corpo vai sem <h1> (o título do post é o H1): o título vale na avaliação e nos dados estruturados.
    assert "<h1" not in result["draft"] and "H1" not in result["seo_review"]["feedback"]
    assert json.loads(structured[0])["headline"] == result["title"] == f"{TOPIC}: guia prático de teste"

    saved = await _rows(Article)
    assert [a.id for a in saved] == [result["article_id"]]
    assert saved[0].html_content == result["draft"] and saved[0].generation_status == "generated"

    name = result["image_url"].rsplit("/", 1)[1]
    image = await client.get(f"/api/v1/files/{name}", headers={"Authorization": ""})
    assert image.status_code == 200 and image.content.startswith(b"\x89PNG")
    assert any(r["path"] == "/wp-json/wp/v2/posts" for r in wordpress.requests)  # links internos do site

    logs = (await client.get("/api/v1/admin/audit-logs")).json()
    assert [(e["operation"], e["status"]) for e in logs] == [("article_generate", "success")]
    stats = (await client.get("/api/v1/admin/system-stats")).json()
    assert stats["total_operations_24h"] == 1 and stats["avg_seo_score"] == result["score"]


async def test_generating_the_same_topic_twice_keeps_both(client, owner):
    from models import Article

    first = (await _generate(client))[-1][1]["data"]["article_id"]
    second = (await _generate(client))[-1][1]["data"]["article_id"]
    assert first != second and len(await _rows(Article)) == 2


async def test_sync_async_and_bulk(client, owner):
    sync = await client.post("/api/v1/articles/generate/sync", json={"topic": TOPIC})
    assert sync.status_code == 200, sync.text
    assert sync.json()["model_used"] == "fake" and sync.json()["word_count"] > 1000

    started = await client.post("/api/v1/articles/generate/async", json={"topic": TOPIC})
    bulk = await client.post("/api/v1/articles/generate/bulk", json=[{"topic": "Primeiro tema"}, {"topic": "Outro tema"}])
    assert bulk.json()["count"] == 2
    ids = [started.json()["task_id"]] + [t["task_id"] for t in bulk.json()["tasks"]]
    for task_id in ids:
        for _ in range(200):
            task = (await client.get(f"/api/v1/articles/tasks/{task_id}")).json()
            if task["status"] in ("done", "failed"):
                break
            await asyncio.sleep(0.05)
        assert task["status"] == "done", task
        assert task["result"]["word_count"] > 1000
    assert (await client.post("/api/v1/articles/generate/bulk", json=[{"topic": TOPIC}] * 21)).status_code == 422
    assert (await client.get("/api/v1/articles/tasks/outra")).status_code == 404


async def test_model_without_answer_ends_in_a_clean_error(client, owner, monkeypatch):
    from models import Article
    from services import llm

    real = llm.generate_text

    async def silent(prompt, **kwargs):
        if kwargs.get("purpose") == "article":
            raise llm.LLMError("o modelo não respondeu com o segredo interno")
        return await real(prompt, **kwargs)

    monkeypatch.setattr(llm, "generate_text", silent)
    events = await _generate(client)
    assert events[-1][0] == "error" and events[-1][1]["data"]["code"] == "GENERATION_FAILED"
    assert "segredo interno" not in json.dumps([d for n, d in events if n == "error"])
    assert [n for n, _ in events].count("error") == 1
    assert await _rows(Article) == []
    sync = await client.post("/api/v1/articles/generate/sync", json={"topic": TOPIC})
    assert sync.status_code == 502 and "Traceback" not in sync.text


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/v1/articles/generate", {"topic": TOPIC}),
    ("POST", "/api/v1/articles/generate/sync", {"topic": TOPIC}),
    ("POST", "/api/v1/articles/generate/async", {"topic": TOPIC}),
    ("POST", "/api/v1/publish/image", {"title": TOPIC}),
    ("POST", "/api/v1/onboarding/generate-topics", {"niche": "x"}),
    ("POST", "/api/v1/onboarding/analyze-site", {"url": "http://127.0.0.1:4632/pagina"}),
])
async def test_without_a_model_the_answer_says_what_to_configure(client, owner, settings_env, method, path, body):
    settings_env(LLM_PROVIDER="gemini", GOOGLE_API_KEY=None)
    response = await client.request(method, path, json=body)
    assert response.status_code == 503, response.text
    assert response.json()["detail"]["code"] == "LLM_NOT_CONFIGURED"


async def test_onboarding_with_the_fake_model(client, owner, wordpress):
    analyzed = await client.post("/api/v1/onboarding/analyze-site", json={"url": f"{wordpress.url}/pagina"})
    assert analyzed.status_code == 200, analyzed.text
    assert analyzed.json()["data"]["brand_name"] == "Marca de teste"
    topics = await client.post("/api/v1/onboarding/generate-topics", json={"niche": "plantas"})
    assert len(topics.json()["topics"]) == 3


# ─── Publicação ─────────────────────────────────────────────────

async def test_publish_through_the_plugin_with_featured_image(client, owner, wordpress):
    await _connect(client, wordpress)
    response = await client.post("/api/v1/publish", json={"title": TOPIC, "content": "<p>texto</p>"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["via"] == "plugin" and body["post_id"] == 1 and body["warnings"] == []
    assert body["status"] == "draft" and body["image_url"].startswith("http://127.0.0.1:4632/api/v1/files/")
    post = wordpress.posts[0]
    assert post["status"] == "draft" and post["auto_seo"] is False and "image_url" not in post
    paths = [(r["method"], r["path"]) for r in wordpress.requests]
    assert ("POST", "/wp-json/wp/v2/media") in paths and ("POST", "/wp-json/wp/v2/posts/1") in paths


async def test_publish_without_the_plugin_uses_the_wordpress_api(client, owner, wordpress):
    wordpress.plugin = False
    await _connect(client, wordpress)
    response = await client.post("/api/v1/publish", json={
        "title": TOPIC, "content": "<p>texto</p>", "status": "publish", "generate_image": False,
    })
    assert response.status_code == 200, response.text
    assert response.json()["via"] == "wordpress_rest" and response.json()["status"] == "publish"
    assert wordpress.posts[0]["title"] == TOPIC


async def test_publish_without_connection_and_with_site_down(client, owner, wordpress):
    nothing = await client.post("/api/v1/publish", json={"title": "t", "content": "c"})
    assert nothing.status_code == 400 and nothing.json()["detail"]["code"] == "WP_NOT_CONFIGURED"
    await client.post("/api/v1/settings/wp-credentials",
                      json={"wp_url": "http://127.0.0.1:1", "wp_user": "a", "wp_app_password": "b"})
    down = await client.post("/api/v1/publish", json={"title": "t", "content": "c", "generate_image": False})
    assert down.status_code == 502 and down.json()["detail"]["code"] == "WP_API_ERROR"


async def test_publisher_node_sends_a_draft_to_the_connected_site(database, wordpress):
    from nodes.publisher import publisher_node
    from state import AgentState

    update = await publisher_node(AgentState(
        goal=TOPIC, draft="<p>texto</p>", wp_url=wordpress.url,
        wp_username=wordpress.user, wp_password=wordpress.password,
    ))
    assert update["published_url"] and wordpress.posts[0]["status"] == "draft"


# ─── Créditos ───────────────────────────────────────────────────

async def test_billing_off_means_no_limit(client, owner):
    from models import CreditTransaction, UserCredits

    balance = (await client.get("/api/v1/credits/balance")).json()
    assert balance["billing"] == "off" and balance["unlimited"] is True
    for method, path, body in (
        ("POST", "/api/v1/credits/deduct", {"action": "article_generate"}),
        ("POST", "/api/v1/credits/checkout", {"plan": "pro"}),
        ("GET", "/api/v1/credits/transactions", None),
        ("POST", "/api/v1/credits/webhook", {"action": "payment.created", "data": {"id": "1"}}),
    ):
        response = await client.request(method, path, json=body)
        assert response.status_code == 503, f"{path} {response.text}"
        assert response.json()["detail"]["code"] == "BILLING_OFF"
    await client.post("/api/v1/articles/generate/sync", json={"topic": TOPIC})
    assert await _rows(UserCredits) == [] and await _rows(CreditTransaction) == []


async def test_billing_on_debits_and_stops_at_zero(client, owner, settings_env):
    from db import get_session
    from models import UserCredits

    settings_env(BILLING="on")
    start = (await client.get("/api/v1/credits/balance")).json()["balance"]
    await _generate(client)
    assert (await client.get("/api/v1/credits/balance")).json()["balance"] == start - 10
    async with get_session() as db:
        user = (await db.execute(select(UserCredits))).scalar_one()
        user.balance = 0
    response = await client.post("/api/v1/articles/generate", json={"topic": TOPIC})
    assert response.status_code == 402
    checkout = await client.post("/api/v1/credits/checkout", json={"plan": "pro"})
    assert checkout.status_code == 503 and checkout.json()["detail"]["code"] == "MERCADOPAGO_NOT_CONFIGURED"


async def test_payment_notice_needs_a_valid_signature_and_counts_once(client, owner, settings_env, monkeypatch):
    import sys
    import types

    from sqlalchemy.exc import IntegrityError

    from db import get_session
    from models import CreditTransaction, UserCredits

    secret = secrets.token_urlsafe(24)
    settings_env(BILLING="on", MERCADOPAGO_ACCESS_TOKEN=secrets.token_urlsafe(24))
    body = {"action": "payment.created", "data": {"id": "987"}}

    unsigned = await client.post("/api/v1/credits/webhook", json=body)
    assert unsigned.status_code == 503  # sem segredo, nada é processado

    settings_env(MERCADOPAGO_WEBHOOK_SECRET=secret)
    assert (await client.post("/api/v1/credits/webhook", json=body)).status_code == 401
    forged = {"x-signature": "ts=1,v1=00", "x-request-id": "r"}
    assert (await client.post("/api/v1/credits/webhook", json=body, headers=forged)).status_code == 401

    payment = {"status": "approved", "external_reference": f"{owner['user']['id']}:pro"}
    sdk = types.SimpleNamespace(payment=lambda: types.SimpleNamespace(get=lambda _id: {"response": payment}))
    monkeypatch.setitem(sys.modules, "mercadopago", types.SimpleNamespace(SDK=lambda _token: sdk))
    digest = hmac.new(secret.encode(), b"id:987;request-id:r;ts:1;", hashlib.sha256).hexdigest()
    signed = {"x-signature": f"ts=1,v1={digest}", "x-request-id": "r"}
    first = await client.post("/api/v1/credits/webhook", json=body, headers=signed)
    second = await client.post("/api/v1/credits/webhook", json=body, headers=signed)
    assert first.json()["status"] == "processed" and second.json()["status"] == "already_processed"
    assert (await _rows(UserCredits))[0].balance == first.json()["credits_added"]

    # Pagamento que nasceu pendente e foi aprovado depois.
    later = hmac.new(secret.encode(), b"id:988;request-id:r;ts:1;", hashlib.sha256).hexdigest()
    updated = await client.post(
        "/api/v1/credits/webhook", json={"action": "payment.updated", "data": {"id": "988"}},
        headers={"x-signature": f"ts=1,v1={later}", "x-request-id": "r"},
    )
    assert updated.json()["status"] == "processed"

    # O banco também recusa o mesmo pagamento duas vezes.
    with pytest.raises(IntegrityError):
        async with get_session() as db:
            db.add(CreditTransaction(firebase_uid="x", amount=1, tx_type="purchase", mp_payment_id="988"))


# ─── Serviços opcionais e isolamento ────────────────────────────

async def test_optional_services_off(client, owner):
    analysis = await client.post("/api/v1/analysis/analyze", json={"keyword": "plantas"})
    assert analysis.status_code == 503 and analysis.json()["detail"]["code"] == "DATAFORSEO_NOT_CONFIGURED"
    assert (await client.get("/api/v1/analysis/health")).json()["status"] == "not_configured"
    models = (await client.get("/api/v1/models")).json()
    assert models["default"] == "gemini-2.5-flash"
    assert (await client.get("/api/v1/reference/benchmarks")).status_code == 200
    assert (await client.get("/api/v1/files/..%2Fauth_secret")).status_code == 404
    assert (await client.get("/api/v1/files/nao-existe.png")).status_code == 404


async def test_brand_and_benchmark_seed(client, owner):
    from seed_benchmarks import seed

    saved = await client.post("/api/v1/settings/brand", json={"brand_name": "Marca", "competitors": ["a"]})
    assert saved.status_code == 200
    assert (await client.get("/api/v1/settings/brand")).json()["competitors"] == ["a"]
    await seed()
    await seed()
    benchmarks = (await client.get("/api/v1/reference/benchmarks")).json()
    assert "geral" in json.dumps(benchmarks)


async def test_each_user_sees_only_its_own_data(client, owner):
    from auth import get_current_uid
    from db import get_session
    from main import app
    from models import AuditLog

    ingested = await client.post("/api/v1/knowledge/ingest", json={"content": "Receita secreta da casa de plantas"})
    assert ingested.status_code == 200, ingested.text
    async with get_session() as db:
        db.add(AuditLog(firebase_uid=owner["user"]["id"], operation_type="x", agent_id="y"))
    await client.post("/api/v1/articles", json={"id": "artigo-1", "title": "Meu"})

    mine = (await client.get("/api/v1/knowledge/search", params={"q": "plantas"})).json()["results"]
    assert len(mine) == 1
    assert len((await client.get("/api/v1/admin/audit-logs")).json()) == 1

    app.dependency_overrides[get_current_uid] = lambda: "outra-pessoa"
    spoofed = {"q": "plantas", "tenant_id": owner["user"]["id"]}
    assert (await client.get("/api/v1/knowledge/search", params=spoofed)).json()["results"] == []
    assert (await client.get("/api/v1/admin/audit-logs")).json() == []
    assert (await client.get("/api/v1/articles")).json() == []
    assert (await client.get("/api/v1/articles/artigo-1")).status_code == 404
    duplicate = await client.post("/api/v1/articles", json={"id": "artigo-1", "title": "Deles"})
    assert duplicate.status_code == 409


async def test_article_crud_errors(client, owner):
    created = await client.post("/api/v1/articles", json={"id": "a1", "title": "Um", "metadata": {"k": 1}})
    assert created.status_code == 201, created.text
    assert (await client.post("/api/v1/articles", json={"id": "a1"})).status_code == 409
    patched = await client.patch("/api/v1/articles/a1", json={"title": None, "folder": "f", "metadata": {"k": 2}})
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "Um" and patched.json()["metadata"] == {"k": 2}
    assert (await client.delete("/api/v1/articles/a1")).status_code == 204
    assert (await client.get("/api/v1/articles/a1")).status_code == 404


async def test_unexpected_error_has_no_trace(database, owner_password, monkeypatch):
    import httpx

    from main import app
    from routers import auth as auth_router

    async def boom():
        raise RuntimeError("detalhe interno")

    monkeypatch.setattr(auth_router, "_has_user", boom)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
        response = await c.get("/api/v1/auth/status")
    assert response.status_code == 500 and response.json()["detail"]["code"] == "INTERNAL_ERROR"
    assert "detalhe interno" not in response.text
