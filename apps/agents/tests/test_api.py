"""Formato dos pedidos, dos eventos e da configuração."""

import json
import re
from pathlib import Path

import pytest

AGENTS = Path(__file__).resolve().parents[1]


@pytest.mark.anyio
async def test_root_returns_app_info(client):
    data = (await client.get("/")).json()
    assert data["app"] == "GrowAds Painel API" and data["docs"] == "/docs"


@pytest.mark.anyio
@pytest.mark.parametrize("body", [{"topic": ""}, {"topic": "Tema válido", "intent": "outra"}])
async def test_generate_rejects_invalid_request(client, owner, body):
    assert (await client.post("/api/v1/articles/generate", json=body)).status_code == 422


def test_article_request_defaults():
    from schemas import ArticleRequest

    request = ArticleRequest(topic="Test")
    assert request.intent == "informational" and request.niche == "geral"


def test_article_request_validation():
    from schemas import ArticleRequest

    with pytest.raises(ValueError):
        ArticleRequest(topic="ab")
    assert ArticleRequest(topic="Marketing Digital", intent="transactional").intent == "transactional"


def test_sse_event_format():
    from schemas import SSEEvent

    text = SSEEvent(event="phase_update", phase="researching", data={"sources_found": 5}).to_sse()
    assert text.startswith("event: phase_update\n") and text.endswith("\n\n")
    data = json.loads(text.split("data: ", 1)[1])
    assert data["phase"] == "researching" and data["data"]["sources_found"] == 5


def test_env_example_lists_every_setting_without_secrets():
    from core.config import Settings

    lines = (AGENTS / ".env.example").read_text().splitlines()
    declared = dict(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=(.*)$", "\n".join(lines), re.M))
    expected = {name.upper() for name in Settings.model_fields} | {"GOOGLE_AI_API_KEY", "SKIP_DOTENV"}
    assert expected - set(declared) == set()
    assert set(declared) - expected == set()
    for name, value in declared.items():
        if any(word in name for word in ("KEY", "SECRET", "TOKEN", "PASSWORD", "AUTH")) and name != "AUTH_MODE":
            assert value.strip() == "", name


def test_no_direct_environment_reads_outside_config():
    offenders = [
        str(path.relative_to(AGENTS))
        for path in (AGENTS / "src").rglob("*.py")
        if path.name != "config.py" and re.search(r"os\.(getenv|environ)", path.read_text())
    ]
    assert offenders == []


def test_html_sanitizer_keeps_the_article_and_drops_what_runs():
    from services.html_sanitizer import sanitize_html

    dirty = (
        '<h2 id="a" onclick="x()">Título</h2><script>alert(1)</script>'
        '<p>Texto <a href="javascript:alert(1)">um</a> <a href="https://example.com/a">dois</a></p>'
        '<img src="x" onerror="alert(1)"><img src="GENERATE_IMAGE: praia" alt="x">'
        '<iframe src="https://example.com"></iframe><svg onload="x()"></svg>'
        '<a href=" JaVaScRiPt:alert(1)">três</a>'
    )
    clean = sanitize_html(dirty)
    lowered = clean.lower()
    for forbidden in ("script", "onclick", "onerror", "onload", "iframe", "<svg", "<img", "alert"):
        assert forbidden not in lowered, forbidden
    assert '<h2 id="a">Título</h2>' in clean and '<a href="https://example.com/a">dois</a>' in clean


def test_schema_block_cannot_be_closed_by_the_title():
    from services.content_enhancer import inject_schema_into_html

    html = inject_schema_into_html("", [{"headline": "</script><script>alert(1)</script>"}])
    assert html.count("</script>") == 1
