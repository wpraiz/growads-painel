"""
Proteção contra requisição para endereço interno (SSRF).

Todo acesso a um endereço informado pela pessoa usa `safe_client()`:
- só `http` e `https`, sem usuário e senha dentro da URL;
- o IP é resolvido e conferido no momento de abrir cada conexão (inclusive em
  redirecionamento), e a conexão vai para o IP conferido: trocar o DNS entre a
  conferência e o acesso não adianta;
- loopback, rede privada, link-local, multicast e metadata de nuvem são recusados.
  `ALLOW_PRIVATE_SITES=1` libera loopback e rede privada (WordPress local e testes).
  Link-local e metadata seguem recusados.
- resposta com tamanho e duração limitados.

`check_url()` é a conferência antecipada, para responder cedo com mensagem clara;
`validate_url()` é a versão síncrona dela e `validate_shape()` olha só o formato.
"""

import asyncio
import ipaddress
import socket
import ssl
import time
from urllib.parse import urlsplit

import httpcore
import httpx

from core.config import USER_AGENT, get_settings

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_RESPONSE_SECONDS = 60
MAX_REDIRECTS = 5

_ALWAYS_BLOCKED = {
    ipaddress.ip_address(value)
    for value in (
        "169.254.169.254",  # metadata (AWS, GCP, Azure e outros)
        "169.254.170.2",    # metadata de contêiner
        "168.63.129.16",    # plataforma Azure: endereço público de uso interno
        "100.100.100.200",  # metadata (Alibaba)
        "fd00:ec2::254",    # metadata AWS em IPv6
    )
}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class BlockedAddress(ValueError):
    """URL recusada pela proteção contra endereço interno."""


class InsecureAddress(BlockedAddress):
    """http:// em endereço público, onde a senha de aplicativo iria sem cifra."""


class ResponseTooLarge(Exception):
    """O site respondeu mais do que a API aceita ler."""


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if ip.ipv4_mapped:
        return ip.ipv4_mapped
    if ip.sixtofour:
        return ip.sixtofour
    if ip.teredo:
        return ip.teredo[1]
    if ip in _NAT64:
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return None


def is_address_allowed(address: str, allow_private: bool = False) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        inner = _embedded_ipv4(ip)
        if inner is not None:
            return is_address_allowed(str(inner), allow_private)
    if ip in _ALWAYS_BLOCKED or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return False
    if ip.is_loopback:
        return allow_private
    if ip.is_reserved:
        return False
    if not ip.is_global:
        # Rede privada, CGNAT e afins.
        return allow_private and (ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10"))
    return True


def resolve_allowed(host: str, port: int) -> list[str]:
    """Resolve o nome e devolve os IPs, só se TODOS forem permitidos."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, ValueError):
        raise BlockedAddress("Não foi possível resolver o endereço do site.")
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    allow_private = get_settings().allow_private_sites
    if not addresses or not all(is_address_allowed(a, allow_private) for a in addresses):
        raise BlockedAddress(
            "Endereço recusado: aponta para rede interna ou reservada. "
            "Para um WordPress local, suba a API com ALLOW_PRIVATE_SITES=1."
        )
    return addresses


def _check_shape(url: str) -> tuple[str, int]:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise BlockedAddress("URL inválida.")
    if parts.scheme.lower() not in ("http", "https"):
        raise BlockedAddress("A URL precisa começar com http:// ou https://.")
    if not parts.hostname:
        raise BlockedAddress("A URL precisa ter um endereço de site.")
    if parts.username is not None or parts.password is not None:
        raise BlockedAddress("A URL não pode conter usuário nem senha.")
    if any(c.isspace() or ord(c) < 32 for c in url) or "\\" in url:
        raise BlockedAddress("URL inválida.")
    return parts.hostname, port or (443 if parts.scheme.lower() == "https" else 80)


def validate_shape(url: str) -> str:
    """Só o formato, sem DNS: serve dentro de validador, que roda no laço de eventos."""
    _check_shape(url)
    return url


def validate_url(url: str) -> str:
    """Confere formato e destino. Levanta `BlockedAddress` (um `ValueError`)."""
    host, port = _check_shape(url)
    resolve_allowed(host, port)
    return url


async def check_url(url: str) -> str:
    return await asyncio.to_thread(validate_url, url)


def require_secure(url: str) -> None:
    """
    Para pedido que leva senha: `http://` só em endereço interno, que só passa por
    `resolve_allowed` com `ALLOW_PRIVATE_SITES=1`.
    """
    host, port = _check_shape(url)
    if urlsplit(url).scheme.lower() == "https":
        return
    if any(ipaddress.ip_address(a.split("%", 1)[0]).is_global for a in resolve_allowed(host, port)):
        raise InsecureAddress(
            "Use https://. Em http://, a senha de aplicativo atravessa a internet sem cifra. "
            "http:// só vale em WordPress local ou de rede privada, com ALLOW_PRIVATE_SITES=1."
        )


async def check_secure(url: str) -> None:
    await asyncio.to_thread(require_secure, url)


class _GuardedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self):
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            addresses = await asyncio.wait_for(asyncio.to_thread(resolve_allowed, host, port), timeout)
        except TimeoutError:
            raise httpcore.ConnectTimeout("tempo esgotado ao resolver o endereço")
        error: Exception | None = None
        for address in addresses:
            try:
                return await self._inner.connect_tcp(
                    address, port, timeout=timeout, local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                error = exc
        raise error or httpcore.ConnectError("sem endereço para conectar")

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise BlockedAddress("Socket local não é permitido.")

    async def sleep(self, seconds):
        await self._inner.sleep(seconds)


class _LimitedStream(httpx.AsyncByteStream):
    def __init__(self, stream: httpx.AsyncByteStream, max_bytes: int, max_seconds: float):
        self._stream = stream
        self._max_bytes = max_bytes
        self._deadline = time.monotonic() + max_seconds

    async def __aiter__(self):
        total = 0
        async for chunk in self._stream:
            total += len(chunk)
            if total > self._max_bytes:
                raise ResponseTooLarge("A resposta do site passou do tamanho aceito.")
            if time.monotonic() > self._deadline:
                raise httpx.ReadTimeout("A resposta do site demorou demais.")
            yield chunk

    async def aclose(self):
        await self._stream.aclose()


class GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(
        self, max_bytes: int = MAX_RESPONSE_BYTES, max_seconds: float = MAX_RESPONSE_SECONDS,
        verify: bool | ssl.SSLContext = True,
    ):
        super().__init__(trust_env=False, verify=verify)
        # httpx não expõe o backend de rede; o teste de troca de DNS trava isso.
        self._pool._network_backend = _GuardedBackend()
        self._max_bytes = max_bytes
        self._max_seconds = max_seconds

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        _check_shape(str(request.url))
        request.headers["Accept-Encoding"] = "identity"
        response = await super().handle_async_request(request)
        encoding = response.headers.get("content-encoding", "identity").lower()
        if encoding not in ("", "identity"):
            # Sem descompressão, o limite de tamanho vale sobre o conteúdo real.
            await response.aclose()
            raise ResponseTooLarge("O site respondeu comprimido mesmo sem a API pedir.")
        response.stream = _LimitedStream(response.stream, self._max_bytes, self._max_seconds)
        return response


def safe_client(
    *, timeout: float = 15.0, follow_redirects: bool = False,
    max_bytes: int = MAX_RESPONSE_BYTES, headers: dict | None = None,
    verify: bool | ssl.SSLContext = True,
) -> httpx.AsyncClient:
    """Cliente HTTP para endereços informados pela pessoa. Ignora proxy do ambiente."""
    return httpx.AsyncClient(
        transport=GuardedTransport(max_bytes=max_bytes, verify=verify),
        timeout=timeout,
        follow_redirects=follow_redirects,
        max_redirects=MAX_REDIRECTS,
        trust_env=False,
        headers={"User-Agent": USER_AGENT, **(headers or {})},
    )
