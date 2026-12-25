"""Autenticação local: o caminho bom e os de abuso."""

import asyncio
import base64
import json
import re
import secrets
import socket
import stat
import sys
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.anyio

EMAIL = "dona@example.com"
# Rotas que respondem sem sessão, e por quê.
PUBLIC_ROUTES = {
    "/", "/api/v1/health",
    "/api/v1/auth/status", "/api/v1/auth/setup", "/api/v1/auth/login",
    "/api/v1/files/{name}",        # imagem com nome aleatório
    "/api/v1/credits/webhook",     # conferido por assinatura
}


async def _login(client, email, password, **kwargs):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password}, **kwargs)


async def test_first_access_creates_the_owner_once(client, owner_password):
    before = (await client.get("/api/v1/auth/status")).json()
    assert before == {
        "mode": "local", "setup_required": True, "setup_token_required": False, "password_min_length": 10,
    }

    created = await client.post("/api/v1/auth/setup", json={"email": "Dona@Example.com ", "password": owner_password})
    assert created.status_code == 201
    body = created.json()
    assert body["user"]["email"] == EMAIL
    assert body["token_type"] == "bearer" and body["expires_at"] > time.time()

    assert (await client.get("/api/v1/auth/status")).json()["setup_required"] is False
    again = await client.post("/api/v1/auth/setup", json={"email": "outra@example.com", "password": owner_password})
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "SETUP_ALREADY_DONE"


async def test_concurrent_first_access_creates_a_single_account(client):
    from sqlalchemy import func, select

    from db import get_session
    from models import LocalUser

    async def attempt(number):
        return await client.post(
            "/api/v1/auth/setup",
            json={"email": f"p{number}@example.com", "password": secrets.token_urlsafe(16)},
        )

    codes = sorted(r.status_code for r in await asyncio.gather(*(attempt(n) for n in range(4))))
    assert codes == [201, 409, 409, 409]
    async with get_session() as db:
        assert await db.scalar(select(func.count()).select_from(LocalUser)) == 1


async def test_password_is_stored_with_scrypt_only(client, owner, owner_password):
    from sqlalchemy import select

    from db import get_session
    from models import LocalUser

    async with get_session() as db:
        user = (await db.execute(select(LocalUser))).scalar_one()
    assert user.password_hash.startswith("scrypt$32768$8$3$")
    assert owner_password not in user.password_hash


async def test_login_me_logout(client, owner, owner_password):
    del client.headers["Authorization"]
    logged = await _login(client, "DONA@example.com", owner_password)
    assert logged.status_code == 200
    headers = {"Authorization": f"Bearer {logged.json()['token']}"}

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.json() == {"id": owner["user"]["id"], "email": EMAIL, "name": "Dona", "role": "owner"}

    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 401


async def test_wrong_password_and_unknown_email_answer_the_same(client, owner):
    wrong = await _login(client, EMAIL, "senha-que-nao-e-esta")
    unknown = await _login(client, "ninguem@example.com", "senha-que-nao-e-esta")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_attempt_limit_blocks_even_the_right_password(client, owner, owner_password):
    for _ in range(5):
        assert (await _login(client, EMAIL, "errada-errada")).status_code == 401
    blocked = await _login(client, EMAIL, owner_password)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    # Trocar o cabeçalho de identidade não zera a contagem.
    again = await _login(client, EMAIL, owner_password, headers={"X-Forwarded-For": "203.0.113.9"})
    assert again.status_code == 429


async def test_attempt_limit_holds_under_parallel_requests(client, owner):
    answers = await asyncio.gather(*(_login(client, EMAIL, "errada-errada") for _ in range(12)))
    codes = [a.status_code for a in answers]
    assert codes.count(401) == 5 and codes.count(429) == 7


async def test_attempt_limit_per_origin_when_rotating_emails(client, owner):
    codes = [(await _login(client, f"x{n}@example.com", "errada-errada")).status_code for n in range(22)]
    assert codes[:20] == [401] * 20
    assert codes[20:] == [429, 429]


async def test_every_route_requires_a_session(client, owner):
    from main import app

    del client.headers["Authorization"]
    checked = 0
    for template, operations in app.openapi()["paths"].items():
        if template in PUBLIC_ROUTES:
            continue
        path = re.sub(r"\{[^}]+\}", "x", template)
        for method in operations:
            response = await client.request(method.upper(), path, json={})
            assert response.status_code == 401, f"{method} {path} respondeu {response.status_code}"
            checked += 1
    assert checked > 30


@pytest.mark.parametrize("headers", [
    {"X-Dev-UID": "dev-user"},
    {"Authorization": "Bearer qualquer-coisa"},
    {"Authorization": "Bearer v1.e30.e30"},
    {"Authorization": "Basic ZG9uYTpzZW5oYQ=="},
])
async def test_shortcuts_and_forged_credentials_are_refused(client, owner, headers):
    del client.headers["Authorization"]
    assert (await client.get("/api/v1/workspaces", headers=headers)).status_code == 401


async def test_tampered_expired_and_foreign_tokens(client, owner):
    from core.security import sign_token

    token = owner["token"]
    prefix, payload, signature = token.split(".")
    data = json.loads(base64.urlsafe_b64decode(payload + "==="))
    data["sub"] = "outra-pessoa"
    forged = base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    expired = sign_token(owner["user"]["id"], data["sid"], int(time.time()) - 1)
    unknown_session = sign_token(owner["user"]["id"], "sessao-que-nao-existe", int(time.time()) + 60)
    for bad in (f"{prefix}.{forged}.{signature}", token[:-2], expired, unknown_session):
        response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad}"})
        assert response.status_code == 401, bad


async def test_token_signed_with_another_secret_is_refused(client, owner, settings_env):
    settings_env(AUTH_SECRET=secrets.token_urlsafe(48))
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_validation_error_does_not_echo_the_password(client):
    secret = "curta-" + secrets.token_hex(1)
    response = await client.post("/api/v1/auth/setup", json={"email": "sem-arroba", "password": secret})
    assert response.status_code == 422
    assert secret not in response.text


async def test_auth_routes_refuse_form_posts(client, owner_password):
    # Um formulário de outro site chegaria sem passar pelo CORS.
    body = json.dumps({"email": EMAIL, "password": owner_password})
    response = await client.post("/api/v1/auth/setup", content=body, headers={"Content-Type": "text/plain"})
    assert response.status_code in (415, 422)
    assert (await client.get("/api/v1/auth/status")).json()["setup_required"] is True


async def test_unknown_host_is_refused(client):
    response = await client.get("/api/v1/auth/status", headers={"Host": "site-alheio.example.com"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "HOST_NOT_ALLOWED"


async def test_cors_only_for_configured_origins(client):
    preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}
    allowed = await client.options("/api/v1/auth/login", headers={"Origin": "http://localhost:4631", **preflight})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:4631"
    refused = await client.options("/api/v1/auth/login", headers={"Origin": "https://example.com", **preflight})
    assert "access-control-allow-origin" not in refused.headers


async def test_setup_token_is_demanded_when_configured(client, settings_env, owner_password):
    code = secrets.token_urlsafe(24)
    settings_env(SETUP_TOKEN=code)
    assert (await client.get("/api/v1/auth/status")).json()["setup_token_required"] is True
    body = {"email": EMAIL, "password": owner_password}
    assert (await client.post("/api/v1/auth/setup", json=body)).status_code == 403
    assert (await client.post("/api/v1/auth/setup", json={**body, "setup_token": "errado"})).status_code == 403
    assert (await client.post("/api/v1/auth/setup", json={**body, "setup_token": code})).status_code == 201


async def test_production_refuses_first_access_without_setup_token(client, settings_env, owner_password):
    settings_env(ENV="production")
    response = await client.post("/api/v1/auth/setup", json={"email": EMAIL, "password": owner_password})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SETUP_TOKEN_REQUIRED"


async def test_health_without_session(client):
    body = (await client.get("/api/v1/health")).json()
    assert body["status"] == "healthy" and body["llm_provider"] == "fake" and body["llm_configured"] is True


# ─── Configuração ───────────────────────────────────────────────

def test_development_secret_is_generated_with_mode_600(tmp_path, settings_env):
    from core.security import get_auth_secret

    settings_env(AUTH_SECRET=None, DATA_DIR=str(tmp_path), ENV="development")
    first = get_auth_secret()
    path = tmp_path / "auth_secret"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert len(first) >= 32 and get_auth_secret() == first
    path.chmod(0o644)
    get_auth_secret()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["auth_secret"]


@pytest.mark.parametrize("values", [
    {"ENV": "production", "AUTH_SECRET": None},
    {"CLOUD_RUN": "1", "AUTH_SECRET": None},
    {"AUTH_SECRET": "curto"},
    {"AUTH_MODE": "firebase", "FIREBASE_PROJECT_ID": None},
    {"AUTH_MODE": "nenhum"},
])
def test_unsafe_auth_configuration_refuses_to_start(values, settings_env, tmp_path):
    from auth import validate_auth_config

    settings_env(DATA_DIR=str(tmp_path), **values)
    with pytest.raises(RuntimeError):
        validate_auth_config()


async def test_local_routes_are_off_in_firebase_mode(client, settings_env, owner_password):
    settings_env(AUTH_MODE="firebase")
    response = await client.post("/api/v1/auth/setup", json={"email": EMAIL, "password": owner_password})
    assert response.status_code == 404
    status = (await client.get("/api/v1/auth/status")).json()
    assert status["mode"] == "firebase" and status["setup_required"] is False


async def test_forwarded_header_does_not_open_a_new_count_in_make_dev(client, owner):
    """Sobe o uvicorn com as opções do `make dev`: sem `--no-proxy-headers`, o cabeçalho troca a origem."""
    root = Path(__file__).resolve().parents[3]
    command = re.search(r"-m uvicorn (main:app[^)&]*)", (root / "Makefile").read_text())
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    args = command.group(1).split()
    args[args.index("--port") + 1] = str(port)
    server = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "uvicorn", *args, "--log-level", "warning", cwd=root / "apps" / "agents" / "src",
    )
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=60) as real:
            for _ in range(600):
                try:
                    await real.get("/api/v1/health")
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.05)
            codes = [(await _login(real, EMAIL, "errada-errada")).status_code for _ in range(5)]
            assert codes == [401] * 5
            forged = [
                (await _login(real, EMAIL, "errada-errada", headers={"X-Forwarded-For": f"203.0.113.{n}"})).status_code
                for n in range(3)
            ]
            assert forged == [429] * 3
    finally:
        server.terminate()
        await server.wait()
