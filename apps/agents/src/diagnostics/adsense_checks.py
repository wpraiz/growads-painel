"""AdSense: o que a máquina vê antes do pedido de análise, e o que fica para conferir à mão."""

import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from diagnostics.fetch import Page, same_site
from diagnostics.items import clip, item, unread
from diagnostics.parse import AdsTxt, PageFacts, plain, read_html, robots_allows

_P = "adsense"
_FEW_POSTS = 10
_STALE_DAYS = 180
GOOGLE_AGENTS = ("Googlebot", "Mediapartners-Google")

# chave → (título, textos de link aceitos, trechos aceitos no último pedaço do endereço)
LEGAL_PAGES = {
    "privacidade": ("Política de privacidade", ("privacidade", "privacy"), ("privacidade", "privacy")),
    "sobre": (
        "Página Sobre",
        ("sobre", "sobre nos", "quem somos", "about", "about us", "sobre o site", "sobre a empresa"),
        ("sobre", "sobre-nos", "quem-somos", "about", "about-us"),
    ),
    "contato": (
        "Página de Contato",
        ("contato", "contatos", "fale conosco", "entre em contato", "contact", "contact us"),
        ("contato", "fale-conosco", "contact", "contact-us"),
    ),
    "termos": ("Termos de uso", ("termos", "terms"), ("termos", "terms", "condicoes-de-uso")),
}
_PARTIAL = ("privacidade", "termos")  # basta o trecho aparecer; os outros pedem o nome inteiro


def find_link(facts: PageFacts, key: str, base: str) -> str:
    """Endereço da página ligada na home, ou vazio."""
    _, texts, slugs = LEGAL_PAGES[key]
    partial = key in _PARTIAL
    by_slug = ""
    for href, text in facts.links:
        if href.startswith("#") or href.lower().startswith(("mailto:", "tel:", "javascript:")):
            continue
        try:
            url = urljoin(base, href.strip()).split("#")[0]
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.scheme not in ("http", "https"):
            continue
        slug = plain(parts.path.rstrip("/").rsplit("/", 1)[-1]).rsplit(".", 1)[0]
        if partial:
            if len(text) <= 60 and any(t in text for t in texts):
                return url
            if not by_slug and any(s in slug for s in slugs):
                by_slug = url
        else:
            if text in texts:
                return url
            if not by_slug and slug in slugs:
                by_slug = url
    return by_slug


def legal_item(key: str, home: Page, link: str, page: Page | None, site_host: str) -> dict:
    title = LEGAL_PAGES[key][0]
    required = key == "privacidade"
    source = "publisher_policies" if required else ""
    missing_state = "problema" if required else "atencao"
    note = "" if required else " Boa prática."
    fix = f"Publique a página e coloque o link “{title}” no rodapé da página inicial.{note}"
    if not home.ok:
        return unread(_P, key, title, f"A página inicial {home.why}.", source)
    if not link:
        return item(_P, key, title, missing_state, "Nenhum link para ela na página inicial.", fix, source)
    if not same_site(urlsplit(link).hostname or "", site_host):
        return item(
            _P, key, title, "atencao",
            f"O link leva a outro domínio e não foi aberto: {clip(link, 100)}.", fix, source,
        )
    if page is None or (not page.answered and page.error_kind not in ("offsite", "redirects")):
        reason = page.why if page else "não foi aberta"
        return unread(_P, key, title, f"A página ligada {reason}.", source)
    if page.error_kind == "offsite":
        return item(_P, key, title, "atencao", "O link redireciona para outro domínio, que não foi aberto.", fix, source)
    if page.ok:
        return item(_P, key, title, "ok", f"Ligada na home e abre: {clip(urlsplit(link).path or '/', 90)}.", "", source)
    return item(_P, key, title, missing_state, f"O link da home leva a uma página que {page.why}.", fix, source)


def posts_item(api: Page) -> dict:
    title = "Posts publicados"
    fix = (
        "Publique conteúdo original com regularidade antes de pedir a análise. O Google não publica um número "
        f"mínimo: o corte de {_FEW_POSTS} posts e {_STALE_DAYS} dias é deste projeto."
    )
    total = api.headers.get("x-wp-total", "")
    if not api.ok or not total.isdigit():
        return unread(_P, "posts", title, f"A API de posts {api.why}; não deu para ler o total.", "ready_pages")
    count = int(total)
    if count == 0:
        return item(_P, "posts", title, "problema", "Nenhum post publicado.", fix, "ready_pages")
    latest = None
    try:
        latest = datetime.fromisoformat(str(json.loads(api.text)[0]["date"]))
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        pass
    when = f"; o mais recente é de {latest.strftime('%d/%m/%Y')}" if latest else ""
    stale = latest is not None and (datetime.now(timezone.utc).date() - latest.date()).days > _STALE_DAYS
    state = "atencao" if count < _FEW_POSTS or stale else "ok"
    return item(_P, "posts", title, state, f"{count} post(s) publicado(s){when}.", fix, "ready_pages")


def latest_post_path(api: Page) -> str:
    try:
        return urlsplit(str(json.loads(api.text)[0]["link"])).path or "/"
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        return "/"


def robots_item(robots: Page, paths: list[str]) -> dict:
    title = "robots.txt e os robôs do Google"
    fix = "Tire o Disallow que atinge Googlebot e Mediapartners-Google (o robô do AdSense)."
    # 429 é limite de pedidos: não diz se o arquivo existe.
    if robots.status is not None and 400 <= robots.status < 500 and robots.status != 429:
        return item(_P, "robots", title, "ok", "Não há robots.txt: nada é bloqueado.", "", "crawler")
    if not robots.ok:
        return unread(_P, "robots", title, f"/robots.txt {robots.why}.", "crawler")
    blocked = [
        agent for agent in GOOGLE_AGENTS if not all(robots_allows(robots.text, agent, path) for path in paths)
    ]
    if blocked:
        return item(_P, "robots", title, "problema", f"Bloqueia: {', '.join(blocked)}.", fix, "crawler")
    return item(_P, "robots", title, "ok", "Não bloqueia a home nem o post mais recente para o Google.", "", "crawler")


def is_sitemap(page: Page) -> bool:
    head = page.text[:4000].lower()
    return page.ok and ("<urlset" in head or "<sitemapindex" in head)


def sitemap_item(tried: list[Page]) -> dict:
    title = "sitemap.xml"
    fix = "Ative o sitemap (o WordPress traz um em /wp-sitemap.xml) e indique o endereço no robots.txt. Boa prática."
    for page in tried:
        if is_sitemap(page):
            return item(_P, "sitemap", title, "ok", f"Sitemap em {clip(urlsplit(page.url).path, 90)}.")
    if any(not p.answered or (p.status or 0) >= 500 for p in tried):
        page = tried[-1]
        return unread(_P, "sitemap", title, f"{clip(urlsplit(page.url).path, 90)} {page.why}.")
    return item(_P, "sitemap", title, "atencao", "Nenhum sitemap encontrado.", fix)


def markup_items(home: Page, facts: PageFacts) -> list[dict]:
    if not home.ok:
        reason = f"A página inicial {home.why}."
        return [unread(_P, "viewport", "Meta viewport", reason), unread(_P, "idioma", "Idioma declarado", reason)]
    responsive = "width=device-width" in facts.viewport.replace(" ", "").lower()
    return [
        item(
            _P, "viewport", "Meta viewport", "ok" if responsive else "problema",
            f"viewport: {clip(facts.viewport, 100)}." if facts.viewport else "A página não declara viewport.",
            'Inclua <meta name="viewport" content="width=device-width, initial-scale=1">. Boa prática.',
        ),
        item(
            _P, "idioma", "Idioma declarado", "ok" if facts.lang else "atencao",
            f"lang=\"{clip(facts.lang, 20)}\"." if facts.lang else "A tag html não declara o idioma.",
            'Declare o idioma, por exemplo <html lang="pt-BR">. Boa prática.',
        ),
    ]


def not_found_item(page: Page) -> dict:
    title = "Página 404 própria"
    fix = "Endereço que não existe deve responder 404 com uma página do site, com caminho de volta. Boa prática."
    if page.status == 404 and not page.error_kind:
        own = page.content_type == "text/html" and "href=" in page.text.lower()
        return item(
            _P, "pagina_404", title, "ok" if own else "atencao",
            "Responde 404 com página do site." if own else "Responde 404 com uma página sem caminho de volta.", fix,
        )
    if page.ok or page.error_kind in ("offsite", "redirects"):
        how = "redireciona" if page.chain or page.error_kind else "responde 200"
        return item(_P, "pagina_404", title, "problema", f"Um endereço que não existe {how}, em vez de 404.", fix)
    return unread(_P, "pagina_404", title, f"O endereço de teste {page.why}.")


def publisher_item(home: Page, ads: AdsTxt | None, ads_file: dict) -> dict:
    title = "ads.txt com o ID de editor"
    fix = "No ads.txt: google.com, pub-SEUNUMERO, DIRECT, f08c47fec0942fa0 (use o ID que a sua conta mostra)."
    if ads is None:
        if ads_file["estado"] == "nao_verificado":
            return unread(_P, "ads_txt_editor", title, "O ads.txt não pôde ser lido.", "adsense_ads_txt")
        return item(_P, "ads_txt_editor", title, "problema", "Não há um ads.txt válido.", fix, "adsense_ads_txt")
    listed = {account.lower() for system, account, _ in ads.records if system == "google.com"}
    listed = {a for a in listed if re.fullmatch(r"pub-\d{10,20}", a)}
    on_page = set(re.findall(r"ca-(pub-\d{10,20})", home.text)) if home.ok else set()
    missing = sorted(on_page - listed)
    if missing:
        state, evidence = "problema", f"A home usa ca-{missing[0]}, que não está no ads.txt."
    elif not listed:
        state, evidence = "problema", "Nenhum ID de editor do Google (google.com, pub-…) no ads.txt."
    elif on_page:
        state, evidence = "ok", "O ID de editor usado na home está no ads.txt."
    else:
        state, evidence = "ok", "Há um ID de editor no ads.txt; a home não mostra o código para comparar."
    return item(_P, "ads_txt_editor", title, state, evidence, fix, "adsense_ads_txt")


def manual_items() -> list[dict]:
    specs = (
        (
            "conteudo", "Conteúdo original e útil", "ready_pages",
            "O conteúdo é seu, acrescenta algo ao visitante e a navegação é clara.",
        ),
        (
            "temas", "Temas e práticas proibidos", "publisher_policies",
            "Nenhuma página tem conteúdo que as políticas de editores do Google não aceitam.",
        ),
        (
            "programa", "Cliques e posição dos anúncios", "program_policies",
            "Ninguém é convidado a clicar, e anúncio não se confunde com menu, botão ou conteúdo.",
        ),
    )
    return [
        item(
            _P, key, title, "manual", "Máquina não confere: é leitura e julgamento.",
            f"Confira: {check}", source,
        )
        for key, title, source, check in specs
    ]


def facts_of(page: Page | None) -> PageFacts:
    return read_html(page.text) if page is not None and page.ok else PageFacts()
