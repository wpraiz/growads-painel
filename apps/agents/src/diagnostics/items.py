"""Formato de cada item e endereço das fontes, abertas e conferidas em 25/12/2026."""

PILLARS = ("security", "ads", "adsense", "adx")
PILLAR_NAMES = {"security": "Security", "ads": "Ads", "adsense": "AdSense", "adx": "AdX"}
STATES = ("ok", "atencao", "problema", "nao_verificado", "manual")
STATE_NAMES = {
    "ok": "ok", "atencao": "atenção", "problema": "problema",
    "nao_verificado": "não verificado", "manual": "conferência manual",
}

_OWASP = "https://secure-headers-project.owasp.org/response-headers/"
_ADSENSE = "https://support.google.com/adsense/answer/"

SOURCES = {
    "hsts": f"{_OWASP}#strict-transport-security",
    "csp": f"{_OWASP}#content-security-policy",
    "content_type": f"{_OWASP}#x-content-type-options",
    "frame": f"{_OWASP}#x-frame-options",
    "referrer": f"{_OWASP}#referrer-policy",
    "permissions": f"{_OWASP}#permissions-policy",
    "wp_hardening": "https://developer.wordpress.org/advanced-administration/security/hardening/",
    "xmlrpc": "https://developer.wordpress.org/apis/xml-rpc/",
    "wp_users": "https://developer.wordpress.org/rest-api/reference/users/",
    "security_txt": "https://www.rfc-editor.org/rfc/rfc9116",
    "ads_txt": (
        "https://github.com/InteractiveAdvertisingBureau/Supply-Chain-Validation/blob/main/ads.txt%20v1.1.md"
    ),
    "adsense_ads_txt": _ADSENSE + "12171612",
    "cmp": _ADSENSE + "13554116",
    "publisher_policies": _ADSENSE + "10502938",
    "privacy_content": _ADSENSE + "1348695",
    "ready_pages": _ADSENSE + "7299563",
    "crawler": _ADSENSE + "10532",
    "program_policies": _ADSENSE + "48182",
    "invalid_traffic": _ADSENSE + "1112983",
    "policy_center": _ADSENSE + "7003627",
    "gam_policies": "https://support.google.com/admanager/answer/10502938",
}


def clip(value: str, size: int = 160) -> str:
    """Trecho vindo do site, em uma linha e com tamanho limitado."""
    text = " ".join("".join(c if c.isprintable() else " " for c in str(value)).split())
    return text if len(text) <= size else text[: size - 1] + "…"


def item(
    pillar: str, key: str, title: str, state: str, evidence: str, fix: str = "", source: str = ""
) -> dict:
    """`source` é a chave em `SOURCES`; vazio quer dizer boa prática, sem exigência oficial citada."""
    return {
        "id": f"{pillar}.{key}",
        "pilar": pillar,
        "titulo": title,
        "estado": state,
        "evidencia": evidence,
        "como_resolver": "" if state == "ok" else fix,
        "fonte_url": SOURCES[source] if source else "",
    }


def unread(pillar: str, key: str, title: str, reason: str, source: str = "") -> dict:
    return item(
        pillar, key, title, "nao_verificado", reason,
        "Confira se o endereço abre em uma janela anônima e rode de novo mais tarde.", source,
    )
