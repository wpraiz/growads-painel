"""Uma rodada: busca as páginas públicas, aplica as conferências e conta o resultado."""

import asyncio
import secrets
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from diagnostics import ads_checks, adsense_checks, adx_checks, security_checks
from diagnostics.fetch import Fetcher, Page, same_site
from diagnostics.items import PILLARS, STATES
from diagnostics.parse import read_ads_txt, read_html, robots_sitemaps


def plain_url(site_url: str) -> str:
    """O mesmo endereço sem HTTPS, para ver se ele redireciona."""
    parts = urlsplit(site_url)
    if parts.scheme.lower() == "http":
        return site_url.rstrip("/") + "/"
    host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
    return f"http://{host}{parts.path.rstrip('/')}/"


def secure_url(site_url: str) -> str:
    parts = urlsplit(site_url)
    return f"https://{parts.netloc}{parts.path.rstrip('/')}/"


def summarize(items: list[dict]) -> dict:
    """Contagem por estado e progresso por pilar. Item manual não entra no progresso."""
    out = {}
    for pillar in PILLARS:
        own = [i for i in items if i["pilar"] == pillar]
        counts = {state: sum(i["estado"] == state for i in own) for state in STATES}
        checked = len(own) - counts["manual"]
        out[pillar] = {
            **counts, "total": len(own), "verificaveis": checked,
            "completo": checked > 0 and counts["ok"] == checked,
        }
    return out


async def run_diagnostic(site_url: str) -> dict:
    site = urlsplit(site_url)
    site_host = site.hostname or ""
    async with Fetcher(site_host) as fetch:
        secure, plain = await asyncio.gather(fetch.get(secure_url(site_url)), fetch.get(plain_url(site_url)))
        if secure.ok:
            home = secure
        elif plain.ok:
            home = plain
        else:
            home = secure if secure.answered else plain

        # As demais requisições usam o endereço em que a home respondeu.
        final = urlsplit(home.chain[-1] if home.chain else home.url)
        if not same_site(final.hostname or "", site_host):
            final = urlsplit(home.url)
        origin = f"{final.scheme}://{final.netloc}/"
        base = f"{final.scheme}://{final.netloc}{site.path.rstrip('/')}/"

        facts = read_html(home.text) if home.ok else read_html("")
        probe = f"growads-diagnostico-{secrets.token_hex(6)}/"
        robots, ads_page, posts, security_txt, xmlrpc, users, author, uploads, feed, missing = await asyncio.gather(
            fetch.get(urljoin(origin, "robots.txt")),
            fetch.get(urljoin(origin, "ads.txt"), offsite=1),
            fetch.get(urljoin(base, "wp-json/wp/v2/posts?per_page=1&_fields=date,link")),
            fetch.get(urljoin(origin, ".well-known/security.txt")),
            fetch.get(urljoin(base, "xmlrpc.php")),
            fetch.get(urljoin(base, "wp-json/wp/v2/users?per_page=10&_fields=id")),
            fetch.get(base + "?author=1"),
            fetch.get(urljoin(base, "wp-content/uploads/")),
            fetch.get(urljoin(base, "feed/")),
            fetch.get(urljoin(base, probe)),
        )

        links = {key: adsense_checks.find_link(facts, key, home.url) for key in adsense_checks.LEGAL_PAGES}
        wanted = [u for u in dict.fromkeys(links.values()) if u and same_site(urlsplit(u).hostname or "", site_host)]
        pages: dict[str, Page] = dict(zip(wanted, await asyncio.gather(*(fetch.get(u) for u in wanted))))

        sitemaps = [await fetch.get(urljoin(origin, "sitemap.xml"))]
        if not adsense_checks.is_sitemap(sitemaps[0]):
            listed = [
                u for u in (robots_sitemaps(robots.text) if robots.ok else [])
                if u.lower().startswith(("http://", "https://")) and same_site(_host(u), site_host)
            ]
            sitemaps.append(await fetch.get((listed or [urljoin(origin, "wp-sitemap.xml")])[0]))
        requests = fetch.count

    file_item, readable = ads_checks.file_item(ads_page)
    ads = read_ads_txt(ads_page.text) if readable else None

    items = [
        *security_checks.https_items(secure, plain),
        *security_checks.header_items(home, facts),
        security_checks.mixed_content_item(home, facts),
        security_checks.version_item(home, facts, feed),
        security_checks.xmlrpc_item(xmlrpc),
        *security_checks.user_items(users, author),
        security_checks.uploads_item(uploads),
        security_checks.security_txt_item(security_txt),
        file_item,
        *ads_checks.content_items(ads),
        *ads_checks.home_items(home, facts),
    ]

    privacy_page = pages.get(links["privacidade"])
    adsense = [
        adsense_checks.legal_item(key, home, links[key], pages.get(links[key]), site_host)
        for key in adsense_checks.LEGAL_PAGES
    ]
    privacy_item = adsense[0]
    paths = list(dict.fromkeys([urlsplit(base).path or "/", adsense_checks.latest_post_path(posts)]))
    adsense += [
        adsense_checks.posts_item(posts),
        adsense_checks.robots_item(robots, paths),
        adsense_checks.sitemap_item(sitemaps),
        *adsense_checks.markup_items(home, facts),
        adsense_checks.not_found_item(missing),
        adsense_checks.publisher_item(home, ads, file_item),
    ]
    adx = [
        adx_checks.base_item(adsense),
        adx_checks.manager_item(ads),
        adx_checks.privacy_text_item(privacy_item, privacy_page, adsense_checks.facts_of(privacy_page)),
        adx_checks.europe_item(home, facts),
        *adx_checks.manual_items(),
    ]
    items += [*adsense, *adsense_checks.manual_items(), *adx]

    return {
        "site_url": site_url,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "requisicoes": requests,
        "itens": items,
        "resumo": summarize(items),
    }


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""
