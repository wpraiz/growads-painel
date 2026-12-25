"""Ads: o ads.txt, os scripts de anúncio e o sinal de consentimento."""

from diagnostics.fetch import Page
from diagnostics.items import item, unread
from diagnostics.parse import AdsTxt, PageFacts

_P = "ads"

AD_SIGNALS = {
    "Google AdSense": ("pagead/js/adsbygoogle.js", "adsbygoogle"),
    "Google Ad Manager": ("tag/js/gpt.js", "googletag.cmd", "googletag.defineslot"),
    "Prebid": ("prebid.js", "pbjs.que"),
}
# Sinais de CMP com TCF (o padrão que o Google exige para anúncio personalizado na Europa).
TCF_SIGNALS = ("__tcfapi", "fundingchoicesmessages.google.com", "consensu.org", "cmp.inmobi.com", "quantcast-choice")
# Plataforma ou aviso de consentimento, com ou sem TCF.
CONSENT_SIGNALS = TCF_SIGNALS + (
    "cookiebot", "cookielaw.org", "onetrust", "cookieyes", "cookie-law-info", "complianz",
    "iubenda", "usercentrics", "privacy-center.org", "borlabs", "cookie-notice", "adopt.min.js",
)


def _lines(numbers: list[int]) -> str:
    shown = ", ".join(str(n) for n in numbers[:8])
    return shown + (" e outras" if len(numbers) > 8 else "")


def file_item(page: Page) -> tuple[dict, bool]:
    """Devolve o item e se o conteúdo pode ser lido como ads.txt."""
    title = "ads.txt no lugar"
    fix = (
        "Sirva o arquivo em /ads.txt, na raiz do domínio, com resposta 200 e tipo text/plain, "
        "sem redirecionar para outro domínio. Em subdomínio, o arquivo do domínio raiz pode valer."
    )

    def make(state: str, evidence: str) -> dict:
        return item(_P, "ads_txt", title, state, evidence, fix, "ads_txt")

    if page.error_kind in ("offsite", "redirects"):
        return make("problema", f"O arquivo {page.error}."), False
    if not page.answered:
        return unread(_P, "ads_txt", title, f"O arquivo {page.why}.", "ads_txt"), False
    if page.status != 200:
        state = "problema" if page.status < 500 else "nao_verificado"
        return make(state, f"/ads.txt respondeu {page.status}."), False
    if page.content_type != "text/plain":
        return make("problema", f"O arquivo veio como {page.content_type or 'tipo não informado'}, não como text/plain."), False
    if page.offsite_hops:
        return make(
            "atencao",
            "O arquivo vem de outro domínio, por um redirecionamento. A especificação aceita um só salto.",
        ), True
    return make("ok", "Responde 200 como texto, dentro do domínio."), True


def content_items(ads: AdsTxt | None) -> list[dict]:
    titles = {
        "sintaxe": "Campos das linhas do ads.txt",
        "variaveis": "OWNERDOMAIN e MANAGERDOMAIN",
        "repetidas": "Linhas repetidas",
        "google": "Linha do Google no ads.txt",
    }
    sources = {"sintaxe": "ads_txt", "variaveis": "ads_txt", "repetidas": "ads_txt", "google": "adsense_ads_txt"}
    if ads is None:
        return [
            unread(_P, key, title, "Não há um ads.txt válido para ler.", sources[key]) for key, title in titles.items()
        ]

    out = []
    if ads.invalid:
        detail = "; ".join(f"linha {n}: {why}" for n, why in ads.invalid[:4])
        state, evidence = "problema", f"{len(ads.invalid)} linha(s) inválida(s). {detail}."
    elif not ads.records:
        state, evidence = "problema", "O arquivo não tem nenhuma linha de vendedor."
    else:
        state, evidence = "ok", f"{len(ads.records)} linha(s) válida(s), com DIRECT ou RESELLER."
    out.append(item(
        _P, "sintaxe", titles["sintaxe"], state, evidence,
        "Cada linha: domínio do sistema, ID da conta, DIRECT ou RESELLER e, se houver, o ID da certificadora.",
        "ads_txt",
    ))

    if ads.bad_variables:
        state, evidence = "problema", "; ".join(f"linha {n}: {why}" for n, why in ads.bad_variables[:4]) + "."
    elif not ads.owner_domains:
        state, evidence = "atencao", "Sem OWNERDOMAIN, que a especificação recomenda."
    elif len(ads.owner_domains) > 1:
        state, evidence = "atencao", "Há mais de um OWNERDOMAIN; só o primeiro vale."
    else:
        manager = f" MANAGERDOMAIN: {', '.join(ads.manager_domains[:3])}." if ads.manager_domains else ""
        state, evidence = "ok", f"OWNERDOMAIN: {ads.owner_domains[0]}.{manager}"
    out.append(item(
        _P, "variaveis", titles["variaveis"], state, evidence,
        "Acrescente OWNERDOMAIN=seudominio e, se um parceiro gerencia a monetização, MANAGERDOMAIN=dominio-do-parceiro.",
        "ads_txt",
    ))

    out.append(item(
        _P, "repetidas", titles["repetidas"], "atencao" if ads.duplicated else "ok",
        f"Linhas repetidas: {_lines(ads.duplicated)}." if ads.duplicated else "Nenhuma linha repetida.",
        "Apague as cópias.", "ads_txt",
    ))

    google = any(system == "google.com" for system, _, _ in ads.records)
    out.append(item(
        _P, "google", titles["google"], "ok" if google else "atencao",
        "Há linha de google.com." if google else "Nenhuma linha de google.com.",
        "Se o site usa AdSense ou Ad Manager, acrescente a linha que a conta do Google mostra.", "adsense_ads_txt",
    ))
    return out


def ad_networks(facts: PageFacts) -> list[str]:
    scripts = facts.scripts.lower()
    found = [name for name, signals in AD_SIGNALS.items() if any(s in scripts for s in signals)]
    if facts.ad_slots and "Google AdSense" not in found:
        found.insert(0, "Google AdSense")
    return found


def has_signal(facts: PageFacts, signals: tuple[str, ...]) -> bool:
    scripts = facts.scripts.lower()
    return any(signal in scripts for signal in signals)


def home_items(home: Page, facts: PageFacts) -> list[dict]:
    if not home.ok:
        reason = f"A página inicial {home.why}."
        return [
            unread(_P, "scripts", "Scripts de anúncio na página inicial", reason),
            unread(_P, "consentimento", "Sinal de plataforma de consentimento", reason, "cmp"),
        ]
    networks = ad_networks(facts)
    consent = has_signal(facts, CONSENT_SIGNALS)
    return [
        item(
            _P, "scripts", "Scripts de anúncio na página inicial", "ok" if networks else "atencao",
            f"Encontrado: {', '.join(networks)}." if networks else "Nenhum script de anúncio conhecido no HTML.",
            "Se o site deveria ter anúncios, confira se o código está na página. "
            "Script carregado só depois de uma ação pode não aparecer aqui.",
        ),
        item(
            _P, "consentimento", "Sinal de plataforma de consentimento", "ok" if consent else "atencao",
            "Há sinal de consentimento na página inicial." if consent else "Nenhum sinal conhecido no HTML.",
            "Instale uma plataforma de consentimento. Para visitantes da Europa, o Google pede uma certificada.",
            "cmp",
        ),
    ]
