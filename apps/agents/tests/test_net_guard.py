"""Proteção contra requisição para endereço interno."""

import socket
from urllib.parse import urlsplit

import pytest

from services.url_validation import (
    BlockedAddress, ResponseTooLarge, is_address_allowed, safe_client, validate_url,
)

pytestmark = pytest.mark.anyio

# Os endereços entram nas URLs por variável: a varredura lê "http://..." como domínio citado.
METADATA = "169.254.169.254"
SHORT_LOOPBACK = "127.1"

ALWAYS_REFUSED = [
    "169.254.169.254", "169.254.170.2", "169.254.0.1", "168.63.129.16", "100.100.100.200", "fd00:ec2::254",
    "fe80::1", "fe80::1%en0", "0.0.0.0", "::", "224.0.0.1", "ff02::1", "255.255.255.255", "240.0.0.1",
    "::ffff:169.254.169.254", "64:ff9b::a9fe:a9fe", "2002:a9fe:a9fe::1",
]
PRIVATE = [
    "127.0.0.1", "127.8.9.1", "::1", "10.0.0.5", "172.16.3.4", "172.31.255.255", "192.168.1.1",
    "100.64.0.1", "fc00::1", "fd12:3456::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1",
    "2002:7f00:1::1",
]
PUBLIC = ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111", "::ffff:8.8.8.8"]


@pytest.mark.parametrize("address", ALWAYS_REFUSED)
def test_metadata_link_local_and_multicast_are_always_refused(address):
    assert not is_address_allowed(address)
    assert not is_address_allowed(address, allow_private=True)


@pytest.mark.parametrize("address", PRIVATE)
def test_private_addresses_need_the_explicit_permission(address):
    assert not is_address_allowed(address)
    assert is_address_allowed(address, allow_private=True)


@pytest.mark.parametrize("address", PUBLIC)
def test_public_addresses_pass(address):
    assert is_address_allowed(address)


@pytest.mark.parametrize("url", [
    "ftp://127.0.0.1/", "file:///etc/hosts", "gopher://127.0.0.1/", "//127.0.0.1/", "127.0.0.1",
    "http://", "http://usuario:senha@127.0.0.1/", "http://example.com@127.0.0.1/",
    "http://127.0.0.1\\@example.com/", "http://127.0.0.1:99999/", "http://exa mple.com/",
])
def test_bad_url_shapes_are_refused_even_with_private_allowed(url):
    with pytest.raises(BlockedAddress):
        validate_url(url)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost:4632/", "http://[::1]/", "http://2130706433/", "http://0x7f000001/",
    f"http://{SHORT_LOOPBACK}/", "http://0/", f"https://{METADATA}/latest/meta-data/", "http://[::ffff:127.0.0.1]/",
])
def test_internal_urls_are_refused_by_default(url, settings_env):
    settings_env(ALLOW_PRIVATE_SITES="0")
    with pytest.raises(BlockedAddress):
        validate_url(url)


def test_name_that_resolves_to_a_mix_is_refused(monkeypatch, settings_env):
    settings_env(ALLOW_PRIVATE_SITES="0")
    monkeypatch.setattr(socket, "getaddrinfo", _resolver(["8.8.8.8", "10.0.0.1"]))
    with pytest.raises(BlockedAddress):
        validate_url("http://misto.example.com/")


def test_unresolvable_name_is_refused(monkeypatch):
    def fail(*args, **kwargs):
        raise socket.gaierror("sem resposta")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    with pytest.raises(BlockedAddress):
        validate_url("http://nao-existe.example.com/")


def _resolver(*answers):
    """getaddrinfo de mentira: uma lista de IPs por chamada; a última se repete."""
    real = socket.getaddrinfo
    queue = list(answers)

    def fake(host, port, *args, **kwargs):
        if not str(host).endswith(".example.com"):
            return real(host, port, *args, **kwargs)
        current = queue.pop(0) if len(queue) > 1 else queue[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in current]

    return fake


async def test_dns_change_between_check_and_connect_is_caught(monkeypatch, settings_env, wordpress):
    settings_env(ALLOW_PRIVATE_SITES="0")
    monkeypatch.setattr(socket, "getaddrinfo", _resolver(["8.8.8.8"], ["127.0.0.1"]))
    url = f"http://troca.example.com:{urlsplit(wordpress.url).port}/wp-json/"
    validate_url(url)  # a primeira resposta é pública
    with pytest.raises(BlockedAddress):
        async with safe_client() as client:
            await client.get(url)
    assert wordpress.requests == []


async def test_connection_goes_to_the_checked_address_keeping_the_host(monkeypatch, wordpress):
    port = urlsplit(wordpress.url).port
    monkeypatch.setattr(socket, "getaddrinfo", _resolver(["127.0.0.1"]))
    async with safe_client() as client:
        response = await client.get(f"http://meusite.example.com:{port}/wp-json/")
    assert response.status_code == 200
    assert wordpress.requests[0]["host"] == f"meusite.example.com:{port}"


@pytest.mark.parametrize("target", [f"http://{METADATA}/latest/meta-data/", "ftp://example.com/x"])
async def test_redirect_to_a_forbidden_target_is_refused(wordpress, target):
    wordpress.redirect_to = target
    with pytest.raises(BlockedAddress):
        async with safe_client(follow_redirects=True) as client:
            await client.get(f"{wordpress.url}/wp-json/")


async def test_redirect_from_a_public_name_to_loopback_is_refused(monkeypatch, settings_env, wordpress):
    settings_env(ALLOW_PRIVATE_SITES="0")
    with pytest.raises(BlockedAddress):
        async with safe_client(follow_redirects=True) as client:
            await client.get(f"{wordpress.url}/wp-json/")
    assert wordpress.requests == []


async def test_response_size_is_limited(wordpress):
    wordpress.body_size = 2048
    with pytest.raises(ResponseTooLarge):
        async with safe_client(max_bytes=1024) as client:
            await client.get(f"{wordpress.url}/wp-json/")


async def test_environment_proxy_is_ignored(monkeypatch, wordpress):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    async with safe_client() as client:
        assert (await client.get(f"{wordpress.url}/wp-json/")).status_code == 200


# ─── Pelas rotas ────────────────────────────────────────────────

INTERNAL = f"http://{METADATA}"


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/v1/settings/wp-credentials", {"wp_url": INTERNAL, "wp_user": "a", "wp_app_password": "b"}),
    ("POST", "/api/v1/wordpress/test", {"wp_url": INTERNAL, "wp_user": "a", "wp_app_password": "b"}),
    ("POST", "/api/v1/workspaces", {"name": "x", "wp_url": INTERNAL}),
    ("GET", f"/api/v1/site/knowledge?wp_url={INTERNAL}", None),
    ("POST", "/api/v1/onboarding/validate-wp", {"wp_url": INTERNAL}),
    ("POST", "/api/v1/onboarding/analyze-site", {"url": INTERNAL}),
])
async def test_routes_refuse_internal_addresses(client, owner, method, path, body):
    response = await client.request(method, path, json=body)
    assert response.status_code in (400, 422), response.text
    assert "recusado" in response.text
