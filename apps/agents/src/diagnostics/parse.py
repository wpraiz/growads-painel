"""Leitura do que veio: HTML, ads.txt e robots.txt. Só biblioteca padrão."""

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

MAX_HTML = 2 * 1024 * 1024
MAX_LINES = 50_000


def plain(text: str) -> str:
    """Minúsculas, sem acento e com um espaço só."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).lower().split())


# ─── HTML ───────────────────────────────────────────────────────

@dataclass
class PageFacts:
    lang: str = ""
    viewport: str = ""
    generators: list[str] = field(default_factory=list)
    meta_csp: bool = False
    links: list[tuple[str, str]] = field(default_factory=list)  # (href, texto)
    resources: list[tuple[str, str, bool]] = field(default_factory=list)  # (tag, url, ativo)
    scripts: str = ""  # endereços e conteúdo dos scripts, para procurar sinais
    body_classes: list[str] = field(default_factory=list)
    text: str = ""
    ad_slots: int = 0


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.facts = PageFacts()
        self._scripts: list[str] = []
        self._text: list[str] = []
        self._link: list | None = None
        self._skip = ""

    def handle_starttag(self, tag, attrs):
        a = {name: (value or "") for name, value in attrs}
        f = self.facts
        if tag == "html":
            f.lang = a.get("lang", "").strip()
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "viewport":
                f.viewport = a.get("content", "")
            elif name == "generator":
                f.generators.append(a.get("content", ""))
            if a.get("http-equiv", "").lower() == "content-security-policy":
                f.meta_csp = True
        elif tag == "body":
            f.body_classes = a.get("class", "").split()
        elif tag == "a" and a.get("href"):
            self._close_link()
            self._link = [a["href"], [a.get("aria-label", ""), a.get("title", "")]]
        elif tag == "ins" and "adsbygoogle" in a.get("class", ""):
            f.ad_slots += 1
        if tag in ("script", "style"):
            self._skip = tag
        if tag == "script":
            self._scripts.append(a.get("src", ""))
        if tag == "link":
            rel = a.get("rel", "").lower().split()
            if "stylesheet" in rel:
                f.resources.append((tag, a.get("href", ""), True))
            if "stylesheet" in rel or "preload" in rel or "preconnect" in rel or "dns-prefetch" in rel:
                self._scripts.append(a.get("href", ""))
        active = {"script": "src", "iframe": "src", "object": "data", "embed": "src", "form": "action"}
        passive = {"img": "src", "video": "src", "audio": "src", "source": "src"}
        if tag in active and a.get(active[tag]):
            f.resources.append((tag, a[active[tag]], True))
            if tag == "iframe":
                self._scripts.append(a["src"])
        elif tag in passive:
            if a.get(passive[tag]):
                f.resources.append((tag, a[passive[tag]], False))
            for candidate in a.get("srcset", "").split(","):
                if candidate.strip():
                    f.resources.append((tag, candidate.split()[0], False))

    def handle_endtag(self, tag):
        if tag == "a":
            self._close_link()
        if tag == self._skip:
            self._skip = ""

    def handle_data(self, data):
        if self._skip == "script":
            self._scripts.append(data)
            return
        if self._skip:
            return
        self._text.append(data)
        if self._link is not None and len(self._link[1]) < 20:
            self._link[1].append(data)

    def _close_link(self):
        if self._link is not None:
            href, parts = self._link
            visible = " ".join(parts[2:]).strip() or " ".join(parts[:2])
            self.facts.links.append((href, plain(visible)[:120]))
            self._link = None


def read_html(html: str) -> PageFacts:
    reader = _Reader()
    try:
        reader.feed(html[:MAX_HTML])
        reader.close()
    except (AssertionError, ValueError):
        pass  # HTML quebrado: fica o que deu para ler
    reader._close_link()
    facts = reader.facts
    facts.scripts = "\n".join(reader._scripts)
    facts.text = plain(" ".join(reader._text))
    return facts


# ─── ads.txt ────────────────────────────────────────────────────

_DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,62})?\.)+[a-z][a-z0-9-]{1,62}$", re.IGNORECASE)
_VARIABLE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)\s*=\s*(.*)$")


def is_domain(value: str) -> bool:
    return bool(_DOMAIN.match(value or ""))


@dataclass
class AdsTxt:
    records: list[tuple[str, str, str]] = field(default_factory=list)  # (sistema, conta, relação)
    invalid: list[tuple[int, str]] = field(default_factory=list)  # (linha, motivo)
    duplicated: list[int] = field(default_factory=list)
    owner_domains: list[str] = field(default_factory=list)
    manager_domains: list[str] = field(default_factory=list)
    bad_variables: list[tuple[int, str]] = field(default_factory=list)


def _record_problem(fields: list[str]) -> str:
    if len(fields) not in (3, 4):
        return "precisa de 3 ou 4 campos separados por vírgula"
    system, account, relation = fields[:3]
    if not is_domain(system):
        return "o primeiro campo não é um domínio"
    if not account or len(account.split()) != 1:
        return "ID da conta vazio ou com espaço"
    if relation.upper() not in ("DIRECT", "RESELLER"):
        return "o terceiro campo precisa ser DIRECT ou RESELLER"
    if len(fields) == 4 and len(fields[3].split()) > 1:
        return "o quarto campo tem espaço"
    return ""


def read_ads_txt(text: str) -> AdsTxt:
    result = AdsTxt()
    seen: set[tuple] = set()
    for number, raw in enumerate(text.lstrip("\ufeff").splitlines()[:MAX_LINES], start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        variable = _VARIABLE.match(line)
        if variable:
            name, value = variable.group(1).upper(), variable.group(2).strip()
            if name == "OWNERDOMAIN":
                if is_domain(value):
                    result.owner_domains.append(value.lower())
                else:
                    result.bad_variables.append((number, "OWNERDOMAIN sem um domínio válido"))
            elif name == "MANAGERDOMAIN":
                domain, _, country = (part.strip() for part in value.partition(","))
                if is_domain(domain) and (not country or (len(country) == 2 and country.isalpha())):
                    result.manager_domains.append(domain.lower())
                else:
                    result.bad_variables.append((number, "MANAGERDOMAIN precisa de domínio e, se houver, país"))
            continue
        fields = [part.strip() for part in line.split(";", 1)[0].split(",")]
        problem = _record_problem(fields)
        if problem:
            result.invalid.append((number, problem))
            continue
        record = (fields[0].lower(), fields[1], fields[2].upper())
        if record in seen:
            result.duplicated.append(number)
        else:
            seen.add(record)
            result.records.append(record)
    return result


# ─── robots.txt ─────────────────────────────────────────────────

def _robots_groups(text: str) -> dict[str, list[tuple[bool, str]]]:
    groups: dict[str, list[tuple[bool, str]]] = {}
    agents: list[str] = []
    in_rules = False
    for raw in text.lstrip("\ufeff").splitlines()[:5000]:
        line = raw.split("#", 1)[0].strip()
        name, separator, value = line.partition(":")
        if not separator:
            continue
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif name in ("allow", "disallow") and agents:
            in_rules = True
            if value:
                for agent in agents:
                    groups[agent].append((name == "allow", value[:300]))
    return groups


def _matches(pattern: str, path: str) -> bool:
    """`*` e `$` do robots.txt sem expressão regular: regra hostil não prende a API."""
    anchored = pattern.endswith("$")
    first, *rest = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(first):
        return False
    position = len(first)
    if not rest:
        return not anchored or position == len(path)
    *middle, last = rest
    for part in middle:
        found = path.find(part, position)
        if found < 0:
            return False
        position = found + len(part)
    if anchored:
        return path.endswith(last) and len(path) - len(last) >= position
    return path.find(last, position) >= 0


# developers.google.com/crawling/docs/crawlers-fetchers/google-special-case-crawlers
_IGNORES_WILDCARD = ("mediapartners-google",)


def robots_allows(text: str, agent: str, path: str) -> bool:
    """
    Regra mais longa que casa vence; no empate, vence o `Allow`. O robô do AdSense
    só obedece ao grupo com o nome dele: o grupo `*` não vale para ele.
    """
    groups = _robots_groups(text)
    name = agent.lower()
    rules = groups.get(name, [] if name in _IGNORES_WILDCARD else groups.get("*", []))
    hits = [(len(pattern), allow) for allow, pattern in rules if _matches(pattern, path[:200])]
    return max(hits)[1] if hits else True


def robots_sitemaps(text: str) -> list[str]:
    found = []
    for line in text.splitlines()[:5000]:
        name, separator, value = line.partition(":")
        if separator and name.strip().lower() == "sitemap" and value.strip():
            found.append(value.strip())
    return found[:5]
