"""Banco, modelo e o caminho do Firebase."""

import secrets
import sys
import types

import pytest


def test_default_database_is_sqlite_in_data_dir(settings_env, tmp_path):
    from db import build_database_url

    settings_env(DATABASE_URL=None, DB_HOST=None, DATA_DIR=str(tmp_path))
    assert build_database_url() == f"sqlite+aiosqlite:///{tmp_path / 'growads.db'}"


def test_postgresql_by_url_or_by_parts(settings_env):
    from sqlalchemy.engine import make_url

    from db import build_database_url

    password = "a@b:" + secrets.token_hex(4)
    settings_env(DATABASE_URL=None, DB_HOST="db.example.com", DB_PASSWORD=password, DB_PORT="6000")
    url = make_url(build_database_url())
    assert url.drivername == "postgresql+asyncpg" and url.password == password and url.port == 6000

    settings_env(DATABASE_URL="postgresql://db.example.com:6000/base")
    assert build_database_url().startswith("postgresql+asyncpg://")


def test_schema_compiles_for_postgresql():
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable

    from models import Base

    ddl = "\n".join(str(CreateTable(t).compile(dialect=postgresql.dialect())) for t in Base.metadata.sorted_tables)
    assert "VECTOR(768)" in ddl and "JSONB" in ddl and "TEXT[]" in ddl


def test_model_names_come_from_the_environment_with_one_default(settings_env):
    from services import llm

    settings_env(LLM_PROVIDER="gemini", LLM_MODEL="modelo-base", WRITER_MODEL="modelo-do-redator",
                 OUTLINE_MODEL=None, ONBOARDING_MODEL=None, EXPANDER_MODEL=None)
    assert llm.resolve_model("writer") == "modelo-do-redator"
    for role in ("outline", "onboarding", "expander"):
        assert llm.resolve_model(role) == "modelo-base"
    settings_env(LLM_PROVIDER="fake")
    assert llm.resolve_model("writer") == "fake"


@pytest.mark.anyio
async def test_fake_model_is_deterministic():
    from services import llm

    first, _ = await llm.generate_text("x", purpose="article", context={"topic": "Tema"})
    second, _ = await llm.generate_text("x", purpose="article", context={"topic": "Tema"})
    assert first == second


@pytest.mark.anyio
async def test_firebase_mode_keeps_verifying_firebase_tokens(client, settings_env, monkeypatch):
    import auth

    good = secrets.token_urlsafe(24)

    def verify(token, app):
        if token != good:
            raise ValueError("recusado")
        return {"uid": "pessoa-do-firebase"}

    firebase_auth = types.SimpleNamespace(verify_id_token=verify)
    monkeypatch.setitem(sys.modules, "firebase_admin.auth", firebase_auth)
    import firebase_admin

    monkeypatch.setattr(firebase_admin, "auth", firebase_auth, raising=False)
    monkeypatch.setattr(auth, "_init_firebase", lambda: object())
    settings_env(AUTH_MODE="firebase", FIREBASE_PROJECT_ID="projeto-de-teste")

    ok = await client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {good}"})
    assert ok.status_code == 200 and ok.json() == []
    bad = await client.get("/api/v1/workspaces", headers={"Authorization": "Bearer outro"})
    assert bad.status_code == 401
