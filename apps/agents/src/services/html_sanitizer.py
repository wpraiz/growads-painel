"""
Limpeza do HTML que vem do modelo: só passam as marcas e os atributos de um artigo.

O texto gerado pode repetir trechos de páginas pesquisadas; nada executável pode
chegar ao painel nem ao WordPress.
"""

import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

_TAGS = {
    "h2", "h3", "h4", "p", "ul", "ol", "li", "strong", "em", "b", "i", "a", "blockquote",
    "table", "thead", "tbody", "tr", "th", "td", "br", "hr", "img", "figure", "figcaption",
    "code", "pre", "span", "div",
}
_VOID = {"br", "hr", "img"}
# O conteúdo destas marcas some junto com elas.
_DROP_CONTENT = {"script", "style", "iframe", "object", "noscript", "template", "svg", "head", "title", "h1"}
_ATTRS = {
    "a": {"href", "title", "rel", "target"},
    "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}


def _safe_url(value: str, schemes: set[str]) -> bool:
    compact = "".join(c for c in value if c > " ")
    try:
        scheme = urlsplit(compact).scheme.lower()
    except ValueError:
        return False
    return scheme in schemes


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._dropping: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_CONTENT:
            self._dropping.append(tag)
            return
        if self._dropping or tag not in _TAGS:
            return
        kept = []
        for name, value in attrs:
            value = value or ""
            if name != "id" and name not in _ATTRS.get(tag, ()):
                continue
            if name == "href" and not _safe_url(value, {"", "http", "https", "mailto"}):
                continue
            if name == "src" and not _safe_url(value, {"http", "https"}):
                continue
            kept.append(f' {name}="{escape(value, quote=True)}"')
        if tag == "img" and not any(k.startswith(" src=") for k in kept):
            return
        self.parts.append(f"<{tag}{''.join(kept)}>")

    def handle_endtag(self, tag):
        if self._dropping:
            if tag == self._dropping[-1]:
                self._dropping.pop()
            return
        if tag in _TAGS and tag not in _VOID:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if not self._dropping:
            self.parts.append(escape(data, quote=False))


_HIDDEN_BLOCK = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")


def visible_html(html: str) -> str:
    """O artigo sem o que o leitor não vê: os blocos <script> (o JSON-LD segue junto no texto) e <style>."""
    return _HIDDEN_BLOCK.sub(" ", html or "")


def count_words(html: str) -> int:
    """Palavras que o leitor vê: sem marcas e sem JSON-LD."""
    return len(_TAG.sub(" ", visible_html(html)).split())


def sanitize_html(html: str) -> str:
    parser = _Sanitizer()
    parser.feed(html or "")
    parser.close()
    return "".join(parser.parts).strip()
