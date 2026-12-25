"""
Ambiente dos testes: SQLite descartável, modelo falso, nenhuma conta externa e
nenhuma conexão fora do loopback.
"""

import atexit
import base64
import json
import os
import secrets
import shutil
import socket
import sys
import tempfile
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

_SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_SRC))

_RUN = Path(__file__).resolve().parents[3] / ".run"
_RUN.mkdir(exist_ok=True)
_TMP = Path(tempfile.mkdtemp(prefix="test-", dir=_RUN))
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

# Variável de serviço externo herdada do terminal não entra no teste.
for _name in list(os.environ):
    if _name.startswith((
        "GOOGLE_", "FIREBASE_", "SUPABASE_", "POSTHOG_", "MERCADOPAGO_", "DATAFORSEO_",
        "TAVILY_", "APIFY_", "DB_", "WP_",
    )) or _name.endswith("_MODEL") or _name in ("DATABASE_URL", "CLOUD_RUN", "SETUP_TOKEN", "CORS_ORIGINS"):
        del os.environ[_name]

os.environ.update(
    SKIP_DOTENV="1",
    ENV="test",
    DATA_DIR=str(_TMP),
    DATABASE_URL=f"sqlite+aiosqlite:///{_TMP / 'test.db'}",
    AUTH_MODE="local",
    AUTH_SECRET=secrets.token_urlsafe(48),
    FERNET_SECRET_KEY=base64.urlsafe_b64encode(os.urandom(32)).decode(),
    LLM_PROVIDER="fake",
    BILLING="off",
    ALLOW_PRIVATE_SITES="1",
    RATE_LIMIT_DEFAULT="10000/minute",
    ALLOWED_HOSTS="127.0.0.1,localhost,[::1]",
    FRONTEND_URL="http://localhost:4631",
    API_BASE_URL="http://127.0.0.1:4632",
)

# ─── Nada sai da máquina ────────────────────────────────────────

_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _is_local(address) -> bool:
    if not isinstance(address, tuple):
        return True  # socket de domínio Unix (usado pelo próprio asyncio)
    return address[0] in ("127.0.0.1", "::1", "localhost")


def _guarded_connect(self, address):
    if not _is_local(address):
        raise AssertionError(f"teste tentou acessar a rede: {address}")
    return _real_connect(self, address)


def _guarded_connect_ex(self, address):
    if not _is_local(address):
        raise AssertionError(f"teste tentou acessar a rede: {address}")
    return _real_connect_ex(self, address)


socket.socket.connect = _guarded_connect
socket.socket.connect_ex = _guarded_connect_ex

import httpx  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def settings_env(monkeypatch):
    """Muda variáveis durante um teste e relê a configuração."""
    from core.config import get_settings

    def apply(**values):
        for name, value in values.items():
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        get_settings.cache_clear()

    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
async def database():
    """Banco novo por teste."""
    from db import engine
    from models import Base

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture
async def client(database):
    from core.security import attempts
    from main import app
    from rate_limit import limiter

    attempts.reset()
    limiter.reset()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=60) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def owner_password():
    return secrets.token_urlsafe(16)


@pytest.fixture
async def owner(client, owner_password):
    """Cria a conta dona e deixa o cliente autenticado."""
    response = await client.post(
        "/api/v1/auth/setup",
        json={"email": "dona@example.com", "password": owner_password, "name": "Dona"},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    client.headers["Authorization"] = f"Bearer {data['token']}"
    return data


# ─── WordPress simulado ─────────────────────────────────────────

class WordPressStub:
    def __init__(self, url: str):
        self.url = url
        self.user = "editora"
        self.password = secrets.token_urlsafe(18)
        self.plugin = True
        self.requests: list[dict] = []
        self.posts: list[dict] = []
        self.store: dict[int, dict] = {}  # o estado atual de cada post
        self.redirect_to = ""
        self.body_size = 0
        self.ignore_date = False  # um WordPress que não mexe na data na atualização

    def change(self, number: int, changes: dict) -> None:
        """Como o núcleo do WordPress: "publish" com data no futuro continua agendado."""
        post = self.store[number]
        if self.ignore_date:
            changes = {k: v for k, v in changes.items() if k != "date"}
        post.update(changes)
        if post.get("status") == "publish" and post.get("date"):
            date = datetime.fromisoformat(post["date"])
            if date.replace(tzinfo=date.tzinfo or timezone.utc) > datetime.now(timezone.utc):
                post["status"] = "future"

    def keep(self, post: dict) -> int:
        self.posts.append(post)
        number = len(self.posts)
        self.store[number] = dict(post, featured_media=0)
        return number

    def authorized(self, header: str) -> bool:
        expected = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
        return header == f"Basic {expected}"


class _Handler(BaseHTTPRequestHandler):
    stub: WordPressStub

    def log_message(self, *args):
        pass

    def _send(self, status: int, body, headers: dict | None = None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _record(self, body: bytes = b""):
        self.stub.requests.append({
            "method": self.command,
            "path": urlsplit(self.path).path,
            "host": self.headers.get("Host", ""),
            "authorization": self.headers.get("Authorization", ""),
            "body": body,
        })

    def do_GET(self):
        self._record()
        path = urlsplit(self.path).path
        stub = self.stub
        if stub.redirect_to:
            return self._send(302, {}, {"Location": stub.redirect_to})
        if stub.body_size:
            return self._send(200, b"x" * stub.body_size)
        if path == "/wp-json/":
            return self._send(200, {"name": "Site de teste", "namespaces": ["wp/v2"]})
        if path == "/wp-json/wp/v2/categories":
            return self._send(200, [{"id": 1, "name": "Guias", "slug": "guias", "count": 1}])
        if path == "/wp-json/wp/v2/posts":
            return self._send(200, [{
                "id": 1, "title": {"rendered": "Post antigo"},
                "link": f"{stub.url}/post-antigo/", "categories": [1],
            }])
        if path.startswith("/wp-json/wp/v2/posts/"):
            post = stub.store.get(int(path.rsplit("/", 1)[1]))
            if post is None:
                return self._send(404, {"code": "rest_post_invalid_id"})
            return self._send(200, {"status": post["status"], "featured_media": post["featured_media"]})
        if path == "/wp-json/wp/v2/users/me":
            if stub.authorized(self.headers.get("Authorization", "")):
                return self._send(200, {"id": 1, "name": stub.user})
            return self._send(401, {"code": "incorrect_password"})
        if path == "/wp-json/wpraiz/v2/check-status" and stub.plugin:
            return self._send(200, {"plugin": "WPRaiz Content API Tool", "version": "2.2.0", "status": "active"})
        if path == "/pagina":
            return self._send(200, b"<html><title>Loja de teste</title></html>")
        return self._send(404, {"code": "rest_no_route"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._record(body)
        path = urlsplit(self.path).path
        stub = self.stub
        if stub.redirect_to:
            return self._send(302, {}, {"Location": stub.redirect_to})
        if not stub.authorized(self.headers.get("Authorization", "")):
            return self._send(401, {"code": "rest_not_logged_in"})
        if path == "/wp-json/wp/v2/media":
            return self._send(201, {"id": 77, "source_url": f"{stub.url}/wp-content/uploads/imagem.png"})
        if path == "/wp-json/wpraiz/v2/create-post" and stub.plugin:
            number = stub.keep(json.loads(body))
            return self._send(201, {
                "message": "criado", "post_id": number, "post_url": f"{stub.url}/?p={number}",
                "edit_url": f"{stub.url}/wp-admin/post.php?post={number}&action=edit",
            })
        if path == "/wp-json/wpraiz/v2/update-post" and stub.plugin:
            changes = json.loads(body)
            number = changes.pop("post_id")
            if number not in stub.store:
                return self._send(404, {"code": "not_found"})
            stub.change(number, changes)
            return self._send(200, {"message": "atualizado", "post_id": number, "post_url": f"{stub.url}/?p={number}"})
        if path == "/wp-json/wp/v2/posts":
            post = json.loads(body)
            number = stub.keep(post)
            return self._send(201, {"id": number, "link": f"{stub.url}/?p={number}", "status": post["status"]})
        if path.startswith("/wp-json/wp/v2/posts/"):
            number = int(path.rsplit("/", 1)[1])
            if number not in stub.store:
                return self._send(404, {"code": "rest_post_invalid_id"})
            stub.change(number, json.loads(body))
            return self._send(200, {"id": number, "status": stub.store[number]["status"]})
        return self._send(404, {"code": "rest_no_route"})


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


@pytest.fixture
def wordpress():
    """WordPress simulado em 127.0.0.1, em porta livre (ou na de `TEST_WP_PORT`)."""
    handler = type("Handler", (_Handler,), {})
    server = _Server(("127.0.0.1", int(os.environ.get("TEST_WP_PORT", "0"))), handler)
    port = server.server_address[1]
    handler.stub = WordPressStub(f"http://127.0.0.1:{port}")
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield handler.stub
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        if block.startswith(":"):
            continue  # comentário de batimento
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        events.append((lines["event"], json.loads(lines["data"])))
    return events
