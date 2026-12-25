"""
Diagnóstico contra um site simulado em 127.0.0.1, em portas livres: HTTPS, com
autoridade certificadora criada no teste, e HTTP.

O site de partida passa em tudo que a máquina confere; cada caso muda uma coisa
e olha o item correspondente.
"""

import asyncio
import datetime
import ipaddress
import json
import os
import socket
import ssl
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from diagnostics import fetch, runner
from diagnostics.parse import read_ads_txt, robots_allows
from routers import diagnostics as router

def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


TLS_PORT = int(os.environ.get("TEST_SITE_TLS_PORT") or _free_port())
HTTP_PORT = int(os.environ.get("TEST_SITE_HTTP_PORT") or _free_port())
SITE = f"https://127.0.0.1:{TLS_PORT}"
PLAIN = f"http://127.0.0.1:{HTTP_PORT}"
# Outro nome para a mesma máquina: conta como "outro domínio".
OTHER = f"http://localhost:{HTTP_PORT}"
PUB = "pub-" + "0" * 16
GOOGLE_LINE = f"google.com, {PUB}, DIRECT, f08c47fec0942fa0\n"

SECURE_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "Content-Security-Policy": "default-src 'self'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=()",
}
AD_SCRIPT = f'<script src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-{PUB}"></script>'
CMP_SCRIPT = f'<script src="https://fundingchoicesmessages.google.com/i/{PUB}"></script>'
LINKS = {
    "privacidade": '<a href="/privacidade/">Política de Privacidade</a>',
    "sobre": '<a href="/sobre/">Sobre</a>',
    "contato": '<a href="/contato/">Contato</a>',
    "termos": '<a href="/termos/">Termos de uso</a>',
}


def home_html() -> str:
    return (
        '<!doctype html><html lang="pt-BR"><head><meta name="viewport" content="width=device-width, initial-scale=1">'
        f"{AD_SCRIPT}{CMP_SCRIPT}</head><body class='home'>{''.join(LINKS.values())}</body></html>"
    )


class Site:
    """Rotas do site simulado. `routes` vale para HTTPS; `plain` para HTTP."""

    def __init__(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        html = "text/html; charset=utf-8"
        text = "text/plain; charset=utf-8"
        later = (now + datetime.timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.requests: list[dict] = []
        self.delay: dict[str, float] = {}
        self.routes = {
            "/": (200, {"Content-Type": html, **SECURE_HEADERS}, home_html()),
            "/privacidade/": (200, {"Content-Type": html}, "<p>Usamos cookies. Terceiros exibem anúncios.</p>"),
            "/sobre/": (200, {"Content-Type": html}, "<p>Sobre</p>"),
            "/contato/": (200, {"Content-Type": html}, "<p>Contato</p>"),
            "/termos/": (200, {"Content-Type": html}, "<p>Termos</p>"),
            "/ads.txt": (
                200, {"Content-Type": text},
                "OWNERDOMAIN=exemplo.com.br\nMANAGERDOMAIN=exemplo.com\n" + GOOGLE_LINE,
            ),
            "/robots.txt": (200, {"Content-Type": text}, "User-agent: *\nDisallow: /wp-admin/\n"),
            "/sitemap.xml": (200, {"Content-Type": "application/xml"}, "<urlset></urlset>"),
            "/.well-known/security.txt": (
                200, {"Content-Type": text}, f"Contact: mailto:seguranca@example.com\nExpires: {later}\n",
            ),
            "/xmlrpc.php": (403, {"Content-Type": html}, ""),
            "/wp-json/wp/v2/users": (401, {"Content-Type": "application/json"}, "{}"),
            "/wp-content/uploads/": (403, {"Content-Type": html}, ""),
            "/wp-json/wp/v2/posts": (
                200, {"Content-Type": "application/json", "X-WP-Total": "24"},
                json.dumps([{"date": now.strftime("%Y-%m-%dT%H:%M:%S"), "link": f"{SITE}/guia/"}]),
            ),
            "/feed/": (200, {"Content-Type": "application/rss+xml"}, "<rss></rss>"),
            "?author=1": (404, {"Content-Type": html}, ""),
            "*": (404, {"Content-Type": html}, "<a href='/'>Voltar</a>"),
        }
        self.plain = {"*": (301, {"Location": f"{SITE}/"}, "")}

    # ─── mudanças usadas pelos casos ───
    def put(self, path: str, status: int = 200, body: str = "", content_type: str = "text/html", **headers):
        self.routes[path] = (status, {"Content-Type": content_type, **headers}, body)

    def change_home(self, old: str = "", new: str = "", add: str = "", drop_header: str = "", **headers):
        status, current, body = self.routes["/"]
        if old:
            assert old in body, old
            body = body.replace(old, new)
        body = body.replace("</body>", add + "</body>")
        current = {k: v for k, v in current.items() if k != drop_header}
        current.update({name.replace("_", "-"): value for name, value in headers.items()})
        self.routes["/"] = (status, current, body)

    def text(self, path: str, body: str):
        self.put(path, body=body, content_type="text/plain")


def _handler(site: Site, table: str, scheme: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            site.requests.append({
                "scheme": scheme, "method": self.command, "path": self.path,
                "agent": self.headers.get("User-Agent", ""), "authorization": self.headers.get("Authorization"),
            })
            routes = getattr(site, table)
            key = "?" + parts.query if parts.query.startswith("author=") else parts.path
            status, headers, body = routes.get(key, routes["*"])
            time.sleep(site.delay.get(key, 0))
            data = body.encode()
            try:
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass  # o diagnóstico desistiu antes (tempo ou tamanho)

        def do_POST(self):
            site.requests.append({"scheme": scheme, "method": "POST", "path": self.path})
            self.send_error(405)

    return Handler


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


def _make_certificate(days: int, folder: str) -> tuple[str, str]:
    """Autoridade e certificado de 127.0.0.1 criados na hora. Devolve os dois arquivos."""
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Autoridade de teste")])
    ca = (
        x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=30)).not_valid_after(now + datetime.timedelta(days=400))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")]))
        .issuer_name(ca_name).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=20))
        .not_valid_after(now + datetime.timedelta(days=days, hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
        .sign(ca_key, hashes.SHA256())
    )
    chain, ca_file = os.path.join(folder, "site.pem"), os.path.join(folder, "ca.pem")
    with open(chain, "wb") as handle:
        handle.write(leaf.public_bytes(serialization.Encoding.PEM))
        handle.write(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ))
    with open(ca_file, "wb") as handle:
        handle.write(ca.public_bytes(serialization.Encoding.PEM))
    return chain, ca_file


@pytest.fixture
def serve(monkeypatch):
    """`serve(site, days=90)` liga o site simulado nos dois protocolos."""
    servers = []

    def start(site: Site, days: int = 90, tls: bool = True):
        folder = tempfile.mkdtemp(dir=os.environ["DATA_DIR"])
        chain, ca_file = _make_certificate(days, folder)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(chain)
        pairs = [(HTTP_PORT, _handler(site, "plain" if tls else "routes", "http"))]
        if tls:
            pairs.append((TLS_PORT, _handler(site, "routes", "https")))
        for port, handler in pairs:
            server = _Server(("127.0.0.1", port), handler)
            if port == TLS_PORT and tls:
                server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            thread.start()
            servers.append((server, thread))
        monkeypatch.setattr(fetch, "tls_verify", lambda: ssl.create_default_context(cafile=ca_file))
        monkeypatch.setattr(runner, "plain_url", lambda _url: PLAIN + "/")
        return site

    yield start
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture(autouse=True)
def _fresh_cooldown():
    router._reserved.clear()
    yield
    router._reserved.clear()


def states(result: dict) -> dict[str, str]:
    return {i["id"]: i["estado"] for i in result["itens"]}


def entry(result: dict, key: str) -> dict:
    return next(i for i in result["itens"] if i["id"] == key)


# ─── Os dois sentidos de cada item ──────────────────────────────

MANUAL = {
    "adsense.conteudo", "adsense.temas", "adsense.programa",
    "adx.cmp_certificada", "adx.trafego", "adx.central", "adx.politicas_ad_manager",
}


@pytest.mark.anyio
async def test_good_site_is_ok_in_everything_a_machine_checks(serve):
    site = serve(Site())
    result = await runner.run_diagnostic(SITE)

    wrong = {k: entry(result, k)["evidencia"] for k, s in states(result).items() if k not in MANUAL and s != "ok"}
    assert wrong == {}
    assert {k for k, s in states(result).items() if s == "manual"} == MANUAL
    for pillar, summary in result["resumo"].items():
        assert summary["completo"], pillar
        assert summary["ok"] == summary["verificaveis"] > 0

    for item in result["itens"]:
        assert set(item) == {"id", "pilar", "titulo", "estado", "evidencia", "como_resolver", "fonte_url"}
        assert item["evidencia"]
        if item["estado"] == "manual":
            assert item["fonte_url"].startswith("https://support.google.com/")
            assert item["como_resolver"]

    # limites: poucas requisições, só leitura, identificadas e sem credencial
    assert result["requisicoes"] == len(site.requests) <= fetch.MAX_REQUESTS
    assert {r["method"] for r in site.requests} == {"GET"}
    assert all(r["agent"].startswith("GrowAdsPainel/") and "diagnostico" in r["agent"] for r in site.requests)
    assert all(r["authorization"] is None for r in site.requests)


def _ads(body: str):
    return lambda s: s.text("/ads.txt", body)


BASE_ADS = "OWNERDOMAIN=exemplo.com.br\nMANAGERDOMAIN=exemplo.com\n" + GOOGLE_LINE

CASES = [
    ("security.https", "problema", lambda s: s.plain.update({"*": (200, {"Content-Type": "text/html"}, "aberto")})),
    ("security.https", "problema", lambda s: (
        s.put("/", 301, Location=f"{PLAIN}/"), s.plain.update({"*": (200, {"Content-Type": "text/html"}, "aberto")}))),
    ("security.hsts", "problema", lambda s: s.change_home(drop_header="Strict-Transport-Security")),
    ("security.hsts", "atencao", lambda s: s.change_home(Strict_Transport_Security="max-age=60")),
    ("security.csp", "atencao", lambda s: s.change_home(drop_header="Content-Security-Policy")),
    ("security.csp", "atencao", lambda s: s.change_home(Content_Security_Policy="upgrade-insecure-requests")),
    ("security.content_type", "problema", lambda s: s.change_home(drop_header="X-Content-Type-Options")),
    ("security.content_type", "problema", lambda s: s.change_home(X_Content_Type_Options="errado, nosniff")),
    ("security.frame", "problema", lambda s: s.change_home(X_Frame_Options="SAMEORIGIN, ALLOWALL")),
    ("adsense.robots", "nao_verificado", lambda s: s.put("/robots.txt", 429)),
    ("security.frame", "problema", lambda s: s.change_home(drop_header="X-Frame-Options")),
    ("security.referrer", "atencao", lambda s: s.change_home(Referrer_Policy="unsafe-url")),
    ("security.permissions", "atencao", lambda s: s.change_home(drop_header="Permissions-Policy")),
    ("security.misto", "atencao", lambda s: s.change_home(add='<img src="http://exemplo.com/a.png">')),
    ("security.misto", "problema", lambda s: s.change_home(add='<script src="http://exemplo.com/a.js"></script>')),
    ("security.versao_wp", "atencao", lambda s: s.change_home(add='<meta name="generator" content="WordPress 6.4.2">')),
    ("security.versao_wp", "atencao", lambda s: s.put(
        "/feed/", body="<generator>https://wordpress.org/?v=6.4.2</generator>", content_type="application/rss+xml")),
    ("security.xmlrpc", "atencao", lambda s: s.put("/xmlrpc.php", 405, "XML-RPC server accepts POST requests only.")),
    ("security.usuarios_api", "atencao", lambda s: s.put(
        "/wp-json/wp/v2/users", body='[{"id":1,"slug":"nome-reservado"}]', content_type="application/json")),
    ("security.usuarios_autor", "atencao", lambda s: s.put("?author=1", 301, Location="/author/nome-reservado/")),
    ("security.usuarios_autor", "atencao", lambda s: s.put("?author=1", body="<body class='archive author'></body>")),
    ("security.uploads", "problema", lambda s: s.put("/wp-content/uploads/", body="<title>Index of /uploads</title>")),
    ("security.security_txt", "atencao", lambda s: s.put("/.well-known/security.txt", 404)),
    ("security.security_txt", "atencao", lambda s: s.text(
        "/.well-known/security.txt", "Contact: mailto:a@example.com\nExpires: 2020-01-01T00:00:00Z\n")),
    ("ads.ads_txt", "problema", lambda s: s.put("/ads.txt", 404)),
    ("ads.ads_txt", "problema", lambda s: s.put("/ads.txt", body=BASE_ADS, content_type="text/html")),
    ("ads.sintaxe", "problema", _ads(BASE_ADS + "google.com, pub-1, DONO\n")),
    ("ads.variaveis", "atencao", _ads(GOOGLE_LINE)),
    ("ads.variaveis", "problema", _ads("OWNERDOMAIN=sem dominio\n" + GOOGLE_LINE)),
    ("ads.repetidas", "atencao", _ads(BASE_ADS + GOOGLE_LINE)),
    ("ads.google", "atencao", _ads("OWNERDOMAIN=exemplo.com.br\nexemplo.com, 12, RESELLER\n")),
    ("ads.scripts", "atencao", lambda s: s.change_home(old=AD_SCRIPT)),
    ("ads.consentimento", "atencao", lambda s: s.change_home(old=CMP_SCRIPT)),
    ("adsense.privacidade", "problema", lambda s: s.change_home(old=LINKS["privacidade"])),
    ("adsense.privacidade", "problema", lambda s: s.put("/privacidade/", 404)),
    ("adsense.privacidade", "atencao", lambda s: s.change_home(
        old=LINKS["privacidade"], new='<a href="https://exemplo.com/p">Privacidade</a>')),
    ("adsense.sobre", "atencao", lambda s: s.change_home(old=LINKS["sobre"])),
    ("adsense.contato", "atencao", lambda s: s.change_home(old=LINKS["contato"])),
    ("adsense.termos", "atencao", lambda s: s.put("/termos/", 404)),
    ("adsense.posts", "problema", lambda s: s.put(
        "/wp-json/wp/v2/posts", body="[]", content_type="application/json", **{"X-WP-Total": "0"})),
    ("adsense.posts", "atencao", lambda s: s.put(
        "/wp-json/wp/v2/posts", body='[{"date":"2020-01-01T00:00:00","link":"/a/"}]',
        content_type="application/json", **{"X-WP-Total": "40"})),
    ("adsense.robots", "problema", lambda s: s.text(
        "/robots.txt", "User-agent: *\nAllow: /\n\nUser-agent: Mediapartners-Google\nDisallow: /\n")),
    ("adsense.robots", "problema", lambda s: s.text("/robots.txt", "User-agent: *\nDisallow: /\n")),
    ("adsense.sitemap", "atencao", lambda s: s.put("/sitemap.xml", 404)),
    ("adsense.viewport", "problema", lambda s: s.change_home(old="width=device-width", new="width=1024")),
    ("adsense.idioma", "atencao", lambda s: s.change_home(old=' lang="pt-BR"')),
    ("adsense.pagina_404", "problema", lambda s: s.routes.update({"*": (200, {"Content-Type": "text/html"}, "oi")})),
    ("adsense.pagina_404", "problema", lambda s: s.routes.update({"*": (301, {"Location": "/sobre/"}, "")})),
    ("adsense.pagina_404", "atencao", lambda s: s.routes.update({"*": (404, {"Content-Type": "text/plain"}, "nada")})),
    ("adsense.ads_txt_editor", "problema", _ads(BASE_ADS.replace(PUB, "pub-" + "9" * 16))),
    ("adsense.ads_txt_editor", "problema", _ads("OWNERDOMAIN=exemplo.com.br\n")),
    ("adx.base_adsense", "problema", lambda s: s.change_home(old=LINKS["privacidade"])),
    ("adx.managerdomain", "manual", _ads("OWNERDOMAIN=exemplo.com.br\n" + GOOGLE_LINE)),
    ("adx.managerdomain", "problema", _ads(BASE_ADS.replace("=exemplo.com\n", "=exemplo.com, BRASIL\n"))),
    ("adx.privacidade_fornecedores", "atencao", lambda s: s.put("/privacidade/", body="<p>Aviso curto.</p>")),
    ("adx.privacidade_fornecedores", "problema", lambda s: s.change_home(old=LINKS["privacidade"])),
    ("adx.consentimento_europa", "atencao", lambda s: s.change_home(old=CMP_SCRIPT)),
    ("adx.consentimento_europa", "atencao", lambda s: s.change_home(
        old=CMP_SCRIPT, new='<script src="/wp-content/plugins/cookie-notice/a.js"></script>')),
]


@pytest.mark.anyio
@pytest.mark.parametrize("key,change", [
    ("security.content_type", lambda s: s.change_home(X_Content_Type_Options="nosniff, nosniff")),
    ("security.frame", lambda s: s.change_home(X_Frame_Options="SAMEORIGIN, sameorigin")),
])
async def test_repeated_header_with_the_same_value_passes(serve, key, change):
    site = Site()
    change(site)
    serve(site)
    item = entry(await runner.run_diagnostic(SITE), key)
    assert item["estado"] == "ok", item["evidencia"]


@pytest.mark.anyio
@pytest.mark.parametrize("key,expected,change", CASES, ids=[f"{k}-{e}-{n}" for n, (k, e, _) in enumerate(CASES)])
async def test_item_does_not_pass(serve, key, expected, change):
    site = Site()
    change(site)
    serve(site)
    result = await runner.run_diagnostic(SITE)

    item = entry(result, key)
    assert item["estado"] == expected, item["evidencia"]
    assert item["como_resolver"]
    assert not result["resumo"][item["pilar"]]["completo"] or expected == "manual"
    # nome de usuário do site não vai para o resultado
    assert "nome-reservado" not in json.dumps(result)


def test_every_machine_item_has_a_case():
    covered = {key for key, _, _ in CASES} | {"security.certificado"}
    machine = {
        "security": "https hsts certificado csp content_type frame referrer permissions misto versao_wp "
        "xmlrpc usuarios_api usuarios_autor uploads security_txt",
        "ads": "ads_txt sintaxe variaveis repetidas google scripts consentimento",
        "adsense": "privacidade sobre contato termos posts robots sitemap viewport idioma pagina_404 ads_txt_editor",
        "adx": "base_adsense managerdomain privacidade_fornecedores consentimento_europa",
    }
    assert covered == {f"{pillar}.{key}" for pillar, keys in machine.items() for key in keys.split()}


@pytest.mark.anyio
@pytest.mark.parametrize("days,expected", [(90, "ok"), (5, "atencao"), (-2, "problema")])
async def test_certificate(serve, days, expected):
    serve(Site(), days=days)
    result = await runner.run_diagnostic(SITE)
    item = entry(result, "security.certificado")
    assert item["estado"] == expected, item["evidencia"]
    if expected == "problema":
        assert "certificado" in item["evidencia"]
        assert states(result)["security.https"] == "problema"
        assert states(result)["security.hsts"] == "nao_verificado"


@pytest.mark.anyio
async def test_site_without_https(serve):
    site = Site()
    serve(site, tls=False)
    result = await runner.run_diagnostic(PLAIN)
    got = states(result)
    assert got["security.https"] == "problema"
    assert got["security.hsts"] == got["security.certificado"] == got["security.misto"] == "nao_verificado"
    assert got["adsense.viewport"] == "ok"  # o resto segue sendo lido por HTTP


@pytest.mark.anyio
async def test_site_that_does_not_answer():
    result = await runner.run_diagnostic(f"http://127.0.0.1:{HTTP_PORT}")
    got = states(result)
    assert got["security.https"] == "problema"
    assert got["adsense.privacidade"] == got["ads.scripts"] == got["ads.ads_txt"] == "nao_verificado"
    assert not any(summary["completo"] for summary in result["resumo"].values())


@pytest.mark.anyio
async def test_ads_txt_redirect_outside_the_domain(serve):
    """Um salto para fora é aceito pela especificação (atenção); dois, não."""
    site = Site()
    site.put("/ads.txt", 301, Location=f"{OTHER}/externo.txt")
    site.plain["/externo.txt"] = (200, {"Content-Type": "text/plain"}, BASE_ADS)
    serve(site)
    result = await runner.run_diagnostic(SITE)
    assert states(result)["ads.ads_txt"] == "atencao"
    assert states(result)["ads.sintaxe"] == "ok"

    site.plain["/externo.txt"] = (301, {"Location": f"{OTHER}/mais-um.txt"}, "")
    result = await runner.run_diagnostic(SITE)
    assert states(result)["ads.ads_txt"] == "problema"
    assert states(result)["ads.sintaxe"] == "nao_verificado"
    assert not any(r["path"] == "/mais-um.txt" for r in site.requests)


@pytest.mark.anyio
async def test_redirect_to_internal_address_is_not_followed(serve):
    """Link-local e metadata seguem recusados; qualquer conexão fora do loopback derruba o teste."""
    site = Site()
    metadata, private, router_ip = "169.254.169.254", "10.0.0.1", "192.168.0.1"
    site.put("/ads.txt", 302, Location=f"http://{metadata}/latest/meta-data/")
    site.put("/wp-content/uploads/", 302, Location=f"http://{private}/")
    site.put("/privacidade/", 302, Location=f"http://{router_ip}/")
    serve(site)
    result = await runner.run_diagnostic(SITE)
    assert entry(result, "ads.ads_txt")["estado"] == "nao_verificado"
    assert "rede interna" in entry(result, "ads.ads_txt")["evidencia"]
    assert states(result)["adsense.privacidade"] == "atencao"
    assert states(result)["adx.privacidade_fornecedores"] == "nao_verificado"


@pytest.mark.anyio
async def test_request_budget(serve, monkeypatch):
    site = serve(Site())
    monkeypatch.setattr(fetch, "MAX_REQUESTS", 4)
    result = await runner.run_diagnostic(SITE)
    assert len(site.requests) <= 4
    assert result["requisicoes"] <= 4
    assert "nao_verificado" in states(result).values()


@pytest.mark.anyio
async def test_redirects_count_and_stop(serve):
    site = Site()
    site.put("/sitemap.xml", 301, Location="/sitemap.xml")
    serve(site)
    result = await runner.run_diagnostic(SITE)
    assert result["requisicoes"] == len(site.requests) <= fetch.MAX_REQUESTS
    assert sum(r["path"] == "/sitemap.xml" for r in site.requests) == fetch.MAX_HOPS + 1


@pytest.mark.anyio
async def test_slow_and_oversized_answers(serve, monkeypatch):
    site = Site()
    site.delay["/xmlrpc.php"] = 1.0
    site.put("/wp-content/uploads/", body="x" * 5000)
    monkeypatch.setattr(fetch, "REQUEST_SECONDS", 0.4)
    monkeypatch.setattr(fetch, "MAX_BYTES", 4000)
    serve(site)
    result = await runner.run_diagnostic(SITE)
    assert entry(result, "security.xmlrpc")["estado"] == "nao_verificado"
    assert "a tempo" in entry(result, "security.xmlrpc")["evidencia"]
    assert entry(result, "security.uploads")["estado"] == "nao_verificado"


def test_ads_txt_reading():
    ads = read_ads_txt(
        "\ufeff# comentário\nOwnerDomain = exemplo.com\nCONTACT=a@example.com\n"
        "google.com, 1, direct, abc # fim\nGOOGLE.com,1,DIRECT\nexemplo.com, 2, RESELLER;ext\n"
        "<html>\nexemplo.com, 3\n"
    )
    assert ads.owner_domains == ["exemplo.com"]
    assert [r[2] for r in ads.records] == ["DIRECT", "RESELLER"]
    assert ads.duplicated == [5]
    assert [number for number, _ in ads.invalid] == [7, 8]


@pytest.mark.parametrize(
    "rules,path,allowed",
    [
        ("User-agent: *\nDisallow: /", "/", False),
        ("User-agent: *\nDisallow:", "/", True),
        ("User-agent: *\nDisallow: /\nAllow: /$", "/", True),
        ("User-agent: *\nDisallow: /*.pdf$", "/a.pdf", False),
        ("User-agent: *\nDisallow: /\nUser-agent: Googlebot\nDisallow: /privado/", "/", True),
        ("User-agent: a\nUser-agent: Googlebot\nDisallow: /", "/", False),
        ("User-agent: *\nDisallow: /a*b*c", "/a-b-c/d", False),
        ("User-agent: *\nDisallow: /a*b*c$", "/a-b-c/d", True),
        ("User-agent: *\nDisallow: /*" + "a*" * 100 + "z$", "/" + "a" * 199, True),
    ],
)
def test_robots_rules(rules, path, allowed):
    assert robots_allows(rules, "Googlebot", path) is allowed


# ─── API: site conectado, autorização e intervalo ───────────────

async def connect(client, wordpress):
    response = await client.post("/api/v1/settings/wp-credentials", json={
        "wp_url": wordpress.url, "wp_user": wordpress.user, "wp_app_password": wordpress.password,
    })
    assert response.status_code == 200, response.text
    return response


async def connect_and_test(client, wordpress):
    await connect(client, wordpress)
    response = await client.post("/api/v1/settings/wp-credentials/test")
    assert response.json()["is_connected"], response.text
    wordpress.requests.clear()


def run_request(url: str, authorized: bool = True) -> dict:
    return {"site_url": url, "authorized": authorized}


@pytest.mark.anyio
async def test_api_needs_session(client):
    assert (await client.get("/api/v1/diagnostics")).status_code == 401
    assert (await client.post("/api/v1/diagnostics/run", json=run_request(SITE))).status_code == 401
    assert (await client.get("/api/v1/diagnostics/export", params={"site_url": SITE})).status_code == 401


@pytest.mark.anyio
async def test_api_only_connected_and_authorized(client, owner, wordpress):
    assert (await client.get("/api/v1/diagnostics")).json()["sites"] == []

    async def refused(body, status, code):
        response = await client.post("/api/v1/diagnostics/run", json=body)
        assert response.status_code == status, response.text
        assert response.json()["detail"]["code"] == code

    await refused(run_request(wordpress.url), 404, "SITE_NOT_CONNECTED")
    await connect(client, wordpress)  # salvo, mas sem teste que passou
    await refused(run_request(wordpress.url), 404, "SITE_NOT_CONNECTED")
    await connect_and_test(client, wordpress)
    await refused(run_request(wordpress.url, authorized=False), 400, "AUTHORIZATION_REQUIRED")
    await refused({"site_url": wordpress.url}, 400, "AUTHORIZATION_REQUIRED")
    await refused(run_request("http://exemplo.com.br"), 404, "SITE_NOT_CONNECTED")
    assert wordpress.requests == []


@pytest.mark.anyio
async def test_api_refuses_internal_address(client, owner, wordpress, settings_env):
    await connect_and_test(client, wordpress)
    settings_env(ALLOW_PRIVATE_SITES="0")
    response = await client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url))
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "WP_URL_BLOCKED"
    assert wordpress.requests == []
    # recusa sem requisição não gasta o intervalo
    settings_env(ALLOW_PRIVATE_SITES="1")
    assert (await client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url))).status_code == 200


@pytest.mark.anyio
async def test_api_run_keeps_last_round_limits_and_exports(client, owner, wordpress, monkeypatch):
    await connect_and_test(client, wordpress)
    before = await client.get("/api/v1/diagnostics/export", params={"site_url": wordpress.url})
    assert before.status_code == 404

    response = await client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url))
    assert response.status_code == 200, response.text
    result = response.json()
    assert 0 < len(wordpress.requests) <= fetch.MAX_REQUESTS
    assert not any(r["authorization"] for r in wordpress.requests)
    sent = len(wordpress.requests)

    again = await client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url))
    assert again.status_code == 429
    assert again.json()["detail"]["code"] == "DIAGNOSTIC_TOO_SOON"
    assert 0 < int(again.headers["Retry-After"]) <= 300
    router._reserved.clear()  # o banco segura o intervalo mesmo depois de religar a API
    assert (await client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url))).status_code == 429
    assert len(wordpress.requests) == sent

    listed = (await client.get("/api/v1/diagnostics")).json()["sites"]
    assert [s["url"] for s in listed] == [wordpress.url]
    assert listed[0]["last_run"]["gerado_em"] == result["gerado_em"]
    assert listed[0]["retry_after"] > 0

    export = await client.get("/api/v1/diagnostics/export", params={"site_url": wordpress.url})
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/markdown")
    assert "attachment" in export.headers["content-disposition"]
    assert "# Diagnóstico" in export.text and "## AdX" in export.text and "- [ ] " in export.text

    # passado o intervalo, roda de novo
    router._reserved.clear()
    later = time.time() + router.COOLDOWN_SECONDS + 1
    monkeypatch.setattr(router.time, "time", lambda: later)
    assert (await client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url))).status_code == 200


@pytest.mark.anyio
async def test_api_two_requests_at_once_run_one_round(client, owner, wordpress):
    await connect_and_test(client, wordpress)
    first, second = await asyncio.gather(*(
        client.post("/api/v1/diagnostics/run", json=run_request(wordpress.url)) for _ in range(2)
    ))
    assert sorted([first.status_code, second.status_code]) == [200, 429]


def test_export_treats_site_text_as_text():
    from diagnostics.items import item
    from diagnostics.report import to_markdown

    run = {
        "site_url": "https://exemplo.com.br", "gerado_em": "2026-12-25T10:00:00+00:00", "requisicoes": 1,
        "itens": [item("security", "x", "Título", "problema", "![img](https://exemplo.com/t) <b>\n# h", "Corrija")],
        "resumo": runner.summarize([]),
    }
    text = to_markdown(run)
    assert "![img](https://" not in text and "<b>" not in text and "\n# h" not in text


def test_adsense_robot_ignores_the_wildcard_group():
    text = "User-agent: Googlebot\nAllow: /\n\nUser-agent: *\nDisallow: /\n"
    assert robots_allows(text, "Googlebot", "/") is True
    assert robots_allows(text, "Mediapartners-Google", "/") is True
    named = "User-agent: *\nAllow: /\n\nUser-agent: Mediapartners-Google\nDisallow: /\n"
    assert robots_allows(named, "Mediapartners-Google", "/") is False


@pytest.mark.parametrize("plain,state", [
    (dict(status=301, error_kind="offsite", error="redireciona para fora do domínio",
          location="http://outro.example.com/"), "problema"),
    (dict(status=301, error_kind="offsite", error="redireciona para fora do domínio",
          location="https://outro.example.com/"), "ok"),
    (dict(error_kind="connect", error="não aceitou a conexão"), "ok"),
    (dict(error_kind="timeout", error="não respondeu a tempo"), "ok"),
    (dict(error_kind="budget", error="ficou sem tempo nesta rodada"), "nao_verificado"),
])
def test_http_leaving_the_site_without_tls(plain, state):
    from diagnostics.security_checks import https_items

    secure = fetch.Page("https://site.example.com/", status=200)
    got = https_items(secure, fetch.Page("http://site.example.com/", **plain))[0]
    assert got["estado"] == state, got["evidencia"]
    if state == "problema":
        assert "outro.example.com" in got["evidencia"]
