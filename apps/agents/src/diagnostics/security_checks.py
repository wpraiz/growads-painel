"""Security: transporte, cabeçalhos e o que o WordPress deixa à mostra."""

import json
import re
import time
from datetime import datetime, timezone

from diagnostics.fetch import Page
from diagnostics.items import clip, item, unread
from diagnostics.parse import PageFacts

_P = "security"
_HSTS_MIN = 180 * 24 * 3600
_CERT_WARNING_DAYS = 14
_HEADER_FIX = "Envie o cabeçalho pela hospedagem, pelo CDN ou por um plugin de cabeçalhos."


def https_items(secure: Page, plain: Page) -> list[dict]:
    """HTTPS e redirecionamento, HSTS e validade do certificado."""
    out = []
    fix = "Ative o certificado na hospedagem e redirecione todo o HTTP para HTTPS com código 301."
    title = "HTTPS com redirecionamento"
    # Houve resposta por conexão segura, mesmo que ela só leve a outro endereço.
    over_tls = secure.status is not None and secure.url.lower().startswith("https://")
    if secure.url.lower().startswith("http://") or secure.location.lower().startswith("http://"):
        out.append(item(_P, "https", title, "problema", "O endereço em HTTPS redireciona para HTTP.", fix, "hsts"))
    elif not over_tls:
        out.append(item(_P, "https", title, "problema", f"Em HTTPS, o site {secure.why}.", fix, "hsts"))
    elif plain.location.lower().startswith("https://") or any(u.lower().startswith("https://") for u in plain.chain):
        out.append(item(_P, "https", title, "ok", "O endereço em HTTP redireciona para HTTPS.", "", "hsts"))
    elif plain.error_kind == "offsite" and plain.location.lower().startswith("http://"):
        out.append(item(
            _P, "https", title, "problema",
            f"O endereço em HTTP leva a outro domínio sem cifra: {clip(plain.location)}.", fix, "hsts",
        ))
    elif plain.error_kind in ("connect", "timeout"):
        out.append(item(_P, "https", title, "ok", "O site abre em HTTPS e o endereço em HTTP não responde.", "", "hsts"))
    elif not plain.answered:
        out.append(unread(_P, "https", title, f"O endereço em HTTP {plain.why}.", "hsts"))
    else:
        out.append(item(
            _P, "https", title, "problema",
            f"O endereço em HTTP respondeu {plain.status} sem levar para HTTPS.", fix, "hsts",
        ))

    if not over_tls:
        out.append(unread(_P, "hsts", "HSTS", "Sem resposta em HTTPS não há como ler o cabeçalho.", "hsts"))
    else:
        value = secure.headers.get("strict-transport-security", "")
        age = re.search(r"max-age\s*=\s*\"?(\d{1,12})", value, re.IGNORECASE)
        fix = "Envie Strict-Transport-Security: max-age=31536000 nas respostas em HTTPS."
        if not age or int(age.group(1)) == 0:
            state, evidence = "problema", f"Cabeçalho ausente ou sem validade ({clip(value) or 'vazio'})."
        elif int(age.group(1)) < _HSTS_MIN:
            state, evidence = "atencao", f"Validade curta, menor que 180 dias: {clip(value)}."
        else:
            state, evidence = "ok", f"Recebido: {clip(value)}."
        out.append(item(_P, "hsts", "HSTS", state, evidence, fix, "hsts"))

    title = "Validade do certificado"
    fix = "Renove o certificado e confira se a renovação automática está ligada."
    if secure.error_kind == "certificado":
        out.append(item(_P, "certificado", title, "problema", f"Em HTTPS, o site {secure.error}.", fix))
    elif secure.cert_expires is None:
        out.append(unread(_P, "certificado", title, "Não houve conexão segura para ler o certificado."))
    else:
        days = int((secure.cert_expires - time.time()) // 86400)
        until = datetime.fromtimestamp(secure.cert_expires, timezone.utc).strftime("%d/%m/%Y")
        state = "ok" if days > _CERT_WARNING_DAYS else "atencao"
        out.append(item(_P, "certificado", title, state, f"Vale até {until} ({days} dias).", fix))
    return out


def _repeated(value: str) -> list[str]:
    """Os valores de um cabeçalho que veio mais de uma vez, sem repetir."""
    return list(dict.fromkeys(part.strip().lower() for part in value.split(",") if part.strip()))


def header_items(home: Page, facts: PageFacts) -> list[dict]:
    specs = (
        ("csp", "Content-Security-Policy", "content-security-policy", "csp"),
        ("content_type", "X-Content-Type-Options", "x-content-type-options", "content_type"),
        ("frame", "Proteção contra moldura", "x-frame-options", "frame"),
        ("referrer", "Referrer-Policy", "referrer-policy", "referrer"),
        ("permissions", "Permissions-Policy", "permissions-policy", "permissions"),
    )
    if not home.ok:
        return [unread(_P, key, title, f"A página inicial {home.why}.", source) for key, title, _, source in specs]

    value = {key: home.headers.get(header, "").strip() for key, _, header, _ in specs}
    csp = value["csp"].lower()
    out = []

    if csp and ("default-src" in csp or "script-src" in csp):
        state, evidence = "ok", f"Recebido: {clip(value['csp'])}."
    elif csp:
        state, evidence = "atencao", f"A política não limita de onde vêm os scripts: {clip(value['csp'])}."
    elif home.headers.get("content-security-policy-report-only"):
        state, evidence = "atencao", "Só há a versão de relatório, que não bloqueia nada."
    elif facts.meta_csp:
        state, evidence = "atencao", "A política vem só em uma tag meta; o cabeçalho não foi enviado."
    else:
        state, evidence = "atencao", "Cabeçalho ausente."
    out.append(item(
        _P, "csp", "Content-Security-Policy", state, evidence,
        "Comece em modo de relatório (Content-Security-Policy-Report-Only), ajuste e depois ative.", "csp",
    ))

    ok = _repeated(value["content_type"])[:1] == ["nosniff"]  # o navegador lê o primeiro
    out.append(item(
        _P, "content_type", "X-Content-Type-Options", "ok" if ok else "problema",
        "Recebido: nosniff." if ok else f"Ausente ou diferente de nosniff ({clip(value['content_type']) or 'vazio'}).",
        "Envie X-Content-Type-Options: nosniff. " + _HEADER_FIX, "content_type",
    ))

    ancestors = re.search(r"frame-ancestors\s+([^;]*)", csp)
    frame = _repeated(value["frame"])
    if ancestors and "*" not in ancestors.group(1).split():
        state, evidence = "ok", f"A CSP limita quem pode embutir o site: frame-ancestors {clip(ancestors.group(1))}."
    elif frame in (["deny"], ["sameorigin"]):
        state, evidence = "ok", f"X-Frame-Options: {clip(value['frame'])}."
    else:
        state, evidence = "problema", "Outro site pode mostrar as suas páginas dentro de uma moldura."
    out.append(item(
        _P, "frame", "Proteção contra moldura", state, evidence,
        "Envie CSP com frame-ancestors 'self' ou X-Frame-Options: SAMEORIGIN.", "frame",
    ))

    referrer = value["referrer"].lower()
    ok = bool(referrer) and referrer.split(",")[-1].strip() != "unsafe-url"
    out.append(item(
        _P, "referrer", "Referrer-Policy", "ok" if ok else "atencao",
        f"Recebido: {clip(value['referrer'])}." if referrer else "Cabeçalho ausente.",
        "Envie Referrer-Policy: strict-origin-when-cross-origin.", "referrer",
    ))

    out.append(item(
        _P, "permissions", "Permissions-Policy", "ok" if value["permissions"] else "atencao",
        f"Recebido: {clip(value['permissions'])}." if value["permissions"] else "Cabeçalho ausente.",
        "Desligue o que o site não usa, por exemplo: camera=(), microphone=(), geolocation=().", "permissions",
    ))
    return out


def mixed_content_item(home: Page, facts: PageFacts) -> dict:
    title = "Conteúdo misto na página inicial"
    if not home.ok:
        return unread(_P, "misto", title, f"A página inicial {home.why}.")
    if not home.url.lower().startswith("https://"):
        return unread(_P, "misto", title, "A página inicial não foi lida em HTTPS.")
    insecure = [(tag, url, active) for tag, url, active in facts.resources if url.strip().lower().startswith("http://")]
    if not insecure:
        return item(_P, "misto", title, "ok", "Nenhum recurso em HTTP na página inicial.")
    state = "problema" if any(active for _, _, active in insecure) else "atencao"
    sample = ", ".join(clip(f"{tag} {url}", 90) for tag, url, _ in insecure[:3])
    return item(
        _P, "misto", title, state, f"{len(insecure)} recurso(s) em HTTP, como: {sample}.",
        "Troque os endereços para HTTPS no tema, nos plugins e no conteúdo.",
    )


def version_item(home: Page, facts: PageFacts, feed: Page) -> dict:
    title = "Versão do WordPress à mostra"
    if not home.ok:
        return unread(_P, "versao_wp", title, f"A página inicial {home.why}.", "wp_hardening")
    found = None
    for generator in facts.generators:
        found = found or re.search(r"wordpress\s+(\d+(?:\.\d+){1,3})", generator, re.IGNORECASE)
    place = "na página inicial"
    if not found and feed.ok:
        found = re.search(r"<generator>[^<]{0,80}?\?v=(\d+(?:\.\d+){1,3})", feed.text)
        place = "no feed"
    if found:
        return item(
            _P, "versao_wp", title, "atencao", f"A versão {found.group(1)} aparece {place}.",
            "Mantenha o WordPress atualizado e remova a tag generator. Boa prática; o link dá o contexto.",
            "wp_hardening",
        )
    return item(_P, "versao_wp", title, "ok", "A versão não aparece na página inicial nem no feed.", "", "wp_hardening")


def xmlrpc_item(page: Page) -> dict:
    title = "xmlrpc.php aberto"
    fix = "Se nada usa XML-RPC, bloqueie o arquivo no servidor ou no CDN. Boa prática; o link explica o que é."
    if page.status in (401, 403, 404, 410):
        return item(_P, "xmlrpc", title, "ok", f"O arquivo respondeu {page.status}.", "", "xmlrpc")
    if page.status == 405 or (page.ok and "XML-RPC server accepts POST requests only" in page.text):
        return item(_P, "xmlrpc", title, "atencao", f"O arquivo está aberto: respondeu {page.status}.", fix, "xmlrpc")
    if page.answered and page.status < 500:
        return item(_P, "xmlrpc", title, "ok", f"Não há XML-RPC respondendo nesse endereço ({page.status}).", "", "xmlrpc")
    return unread(_P, "xmlrpc", title, f"O endereço {page.why}.", "xmlrpc")


def user_items(api: Page, author: Page) -> list[dict]:
    """Só a contagem entra na evidência: nome de usuário não é guardado."""
    title = "Lista de usuários pela API"
    fix = "Limite a rota /wp-json/wp/v2/users a quem está logado. Boa prática; o link mostra a rota."
    users = None
    if api.ok:
        try:
            data = json.loads(api.text)
            users = data if isinstance(data, list) else None
        except (ValueError, RecursionError):
            users = None
    if users:
        first = item(
            _P, "usuarios_api", title, "atencao",
            f"Sem login, a API listou {len(users)} usuário(s).", fix, "wp_users",
        )
    elif users == [] or api.status in (401, 403, 404):
        first = item(_P, "usuarios_api", title, "ok", "Sem login, a API não lista usuários.", "", "wp_users")
    else:
        first = unread(_P, "usuarios_api", title, f"A rota de usuários {api.why}; não deu para ler a lista.", "wp_users")

    title = "Usuário revelado por ?author="
    fix = "Redirecione os pedidos com ?author= para a página inicial. Boa prática."
    classes = read_body_classes(author)
    targets = [author.location, *author.chain]
    if any("/author/" in target.lower() for target in targets) or (author.ok and "author" in classes):
        second = item(
            _P, "usuarios_autor", title, "atencao",
            "O endereço ?author=1 leva à página do autor, que mostra o nome de usuário.", fix,
        )
    elif author.answered and author.status < 500:
        second = item(_P, "usuarios_autor", title, "ok", f"?author=1 não revelou usuário (respondeu {author.status}).")
    else:
        second = unread(_P, "usuarios_autor", title, f"O endereço {author.why}.")
    return [first, second]


def read_body_classes(page: Page) -> list[str]:
    body = re.search(r"<body\b[^>]{0,2000}?\bclass=[\"']([^\"']{0,2000})", page.text, re.IGNORECASE)
    return body.group(1).lower().split() if body else []


def uploads_item(page: Page) -> dict:
    title = "Listagem da pasta de uploads"
    fix = "Desligue a listagem de diretório no servidor (no Apache, Options -Indexes)."
    if page.ok and re.search(r"<(title|h1)>\s*Index of\b", page.text, re.IGNORECASE):
        return item(_P, "uploads", title, "problema", "A pasta de uploads mostra a lista de arquivos.", fix)
    if page.answered and page.status < 500:
        return item(_P, "uploads", title, "ok", f"A pasta não lista arquivos (respondeu {page.status}).")
    return unread(_P, "uploads", title, f"A pasta {page.why}.")


def security_txt_item(page: Page) -> dict:
    title = "security.txt"
    fix = (
        "Publique /.well-known/security.txt em texto puro, com as linhas Contact e Expires "
        "(data no futuro, de preferência a menos de um ano)."
    )
    missing = item(_P, "security_txt", title, "atencao", "O arquivo não existe.", fix, "security_txt")
    if page.status in (404, 410) or (page.ok and page.content_type == "text/html"):
        return missing
    if not page.ok:
        return unread(_P, "security_txt", title, f"O endereço {page.why}.", "security_txt")

    def field_value(name: str) -> str:
        found = re.search(rf"^{name}\s*:\s*(\S.*)$", page.text, re.IGNORECASE | re.MULTILINE)
        return found.group(1).strip() if found else ""

    problems = []
    if page.content_type != "text/plain":
        problems.append("não é servido como text/plain")
    if not field_value("Contact"):
        problems.append("sem a linha Contact")
    expires = field_value("Expires")
    try:
        when = datetime.fromisoformat(expires.upper().replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if when < datetime.now(timezone.utc):
            problems.append("a data de Expires já passou")
    except ValueError:
        problems.append("sem uma linha Expires com data válida")
    if not page.url.lower().startswith("https://"):
        problems.append("foi lido sem HTTPS")
    if problems:
        return item(_P, "security_txt", title, "atencao", f"O arquivo {', '.join(problems)}.", fix, "security_txt")
    return item(_P, "security_txt", title, "ok", "Arquivo com Contact e Expires válidos.", "", "security_txt")
