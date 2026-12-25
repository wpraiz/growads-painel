"""
Requisições de uma rodada: poucas, curtas, identificadas e só de leitura.

Todo acesso passa pela proteção contra endereço interno (`services/url_validation.py`).
Redirecionamento é seguido à mão, para contar cada requisição e não sair do site.
"""

import asyncio
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from core.config import USER_AGENT
from services.url_validation import BlockedAddress, ResponseTooLarge, safe_client

MAX_REQUESTS = 25
REQUEST_SECONDS = 6.0
RUN_SECONDS = 25.0  # abaixo do tempo limite do repasse do painel (30 s)
MAX_BYTES = 3 * 1024 * 1024
MAX_HOPS = 3
PARALLEL = 4
AGENT = f"{USER_AGENT} (diagnostico somente leitura; +https://github.com/wpraiz/growads-painel)"


def tls_verify() -> bool | ssl.SSLContext:
    """Conferência do certificado. Os testes trocam por uma autoridade própria."""
    return True


def bare_host(host: str) -> str:
    return (host or "").lower().rstrip(".").removeprefix("www.")


def same_site(host: str, site_host: str) -> bool:
    """Mesmo nome, com ou sem `www.`, ou um subdomínio do outro."""
    a, b = bare_host(host), bare_host(site_host)
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


@dataclass
class Page:
    url: str
    status: int | None = None
    headers: httpx.Headers = field(default_factory=httpx.Headers)
    text: str = ""
    error: str = ""
    error_kind: str = ""  # certificado, tls, blocked, timeout, connect, too_large, budget, offsite, redirects
    location: str = ""  # destino de um redirecionamento que não foi seguido
    chain: list[str] = field(default_factory=list)
    offsite_hops: int = 0
    cert_expires: float | None = None

    @property
    def answered(self) -> bool:
        return self.status is not None and not self.error_kind

    @property
    def ok(self) -> bool:
        return self.answered and self.status == 200

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    @property
    def why(self) -> str:
        """O que veio, como continuação de uma frase: "respondeu 500", "não respondeu a tempo"."""
        if self.error:
            return self.error
        return f"respondeu {self.status}"


def _tls_reason(exc: BaseException) -> tuple[str, str]:
    """`(tipo, frase)` quando o que impediu foi a conexão segura; senão, dois vazios."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return "certificado", f"teve o certificado recusado ({current.verify_message})"
        if isinstance(current, ssl.SSLError):
            return "tls", "não aceitou a conexão segura"
        current = current.__cause__ or current.__context__
    text = str(exc)
    if "CERTIFICATE_VERIFY_FAILED" in text:
        return "certificado", "teve o certificado recusado"
    return ("tls", "não aceitou a conexão segura") if "SSL" in text else ("", "")


def _certificate_end(response: httpx.Response) -> float | None:
    stream = response.extensions.get("network_stream")
    tls = stream.get_extra_info("ssl_object") if stream is not None else None
    if tls is None:
        return None
    try:
        not_after = (tls.getpeercert() or {}).get("notAfter")
        return float(ssl.cert_time_to_seconds(not_after)) if not_after else None
    except (ValueError, OSError):
        return None


class Fetcher:
    def __init__(self, site_host: str):
        self.site_host = site_host
        self.count = 0
        self._deadline = time.monotonic() + RUN_SECONDS
        self._gate = asyncio.Semaphore(PARALLEL)
        self._client = safe_client(
            timeout=REQUEST_SECONDS, max_bytes=MAX_BYTES, headers={"User-Agent": AGENT}, verify=tls_verify()
        )

    async def __aenter__(self) -> "Fetcher":
        return self

    async def __aexit__(self, *_exc) -> None:
        await self._client.aclose()

    async def get(self, url: str, *, follow: bool = True, offsite: int = 0) -> Page:
        """
        GET que nunca levanta erro. `offsite` é quantos redirecionamentos podem sair
        do site; depois de sair, nenhum outro é seguido (regra do ads.txt).
        """
        chain: list[str] = []
        left_site = 0
        for _ in range(MAX_HOPS + 1):
            page = await self._one(url)
            page.chain, page.offsite_hops = chain, left_site
            location = page.headers.get("location", "") if page.status in (301, 302, 303, 307, 308) else ""
            if not (follow and location):
                page.location = location
                return page
            try:
                target = urljoin(url, location)
                host = urlsplit(target).hostname or ""
            except ValueError:
                page.error, page.error_kind = "redireciona para um endereço inválido", "redirects"
                return page
            outside = not same_site(host, self.site_host)
            if left_site or (outside and offsite <= 0):
                page.location, page.offsite_hops = target, left_site + 1
                page.error, page.error_kind = "redireciona para fora do domínio", "offsite"
                return page
            if outside:
                left_site += 1
            chain.append(target)
            url = target
        page.location = url
        page.error, page.error_kind = "redireciona vezes demais", "redirects"
        return page

    async def _one(self, url: str) -> Page:
        async with self._gate:
            if self.count >= MAX_REQUESTS:
                return Page(url, error="ficou fora do limite de requisições da rodada", error_kind="budget")
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                return Page(url, error="ficou sem tempo nesta rodada", error_kind="budget")
            self.count += 1
            try:
                async with asyncio.timeout(min(REQUEST_SECONDS, remaining)):
                    async with self._client.stream("GET", url) as response:
                        expires = _certificate_end(response)
                        await response.aread()
                return Page(
                    url, status=response.status_code, headers=response.headers,
                    text=response.text, cert_expires=expires,
                )
            except BlockedAddress:
                return Page(url, error="foi recusado: aponta para rede interna ou reservada", error_kind="blocked")
            except ResponseTooLarge:
                return Page(url, error="respondeu mais do que o diagnóstico aceita ler", error_kind="too_large")
            except (TimeoutError, httpx.TimeoutException):
                return Page(url, error="não respondeu a tempo", error_kind="timeout")
            except (httpx.HTTPError, httpx.InvalidURL, ssl.SSLError, OSError, ValueError, LookupError) as exc:
                kind, reason = _tls_reason(exc) if url.lower().startswith("https:") else ("", "")
                if reason:
                    return Page(url, error=reason, error_kind=kind)
                return Page(url, error="não aceitou a conexão", error_kind="connect")
