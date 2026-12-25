"""AdX: a base do AdSense mais os pontos de parceiro, consentimento e conta no Ad Manager."""

from diagnostics.ads_checks import CONSENT_SIGNALS, TCF_SIGNALS, has_signal
from diagnostics.fetch import Page
from diagnostics.items import item, unread
from diagnostics.parse import AdsTxt, PageFacts

_P = "adx"
_VENDOR_WORDS = ("terceiros", "fornecedores", "parceiros de publicidade", "third party", "third-party", "vendors")


def base_item(adsense: list[dict]) -> dict:
    title = "Base do AdSense"
    machine = [i for i in adsense if i["estado"] != "manual"]
    done = sum(i["estado"] == "ok" for i in machine)
    if done == len(machine):
        state = "ok"
    elif any(i["estado"] == "problema" for i in machine):
        state = "problema"
    elif any(i["estado"] == "atencao" for i in machine):
        state = "atencao"
    else:
        state = "nao_verificado"
    return item(
        _P, "base_adsense", title, state, f"{done} de {len(machine)} itens do AdSense em ok.",
        "Resolva primeiro os itens do AdSense: eles valem para o AdX.",
    )


def manager_item(ads: AdsTxt | None) -> dict:
    title = "MANAGERDOMAIN quando há parceiro"
    if ads is None:
        return unread(_P, "managerdomain", title, "Não há um ads.txt válido para ler.", "ads_txt")
    if any("MANAGERDOMAIN" in why for _, why in ads.bad_variables):
        return item(
            _P, "managerdomain", title, "problema", "Há um MANAGERDOMAIN escrito fora do formato.",
            "Use MANAGERDOMAIN=dominio-do-parceiro e, se quiser, a vírgula e o país com duas letras.", "ads_txt",
        )
    if ads.manager_domains:
        return item(
            _P, "managerdomain", title, "ok", f"MANAGERDOMAIN: {', '.join(ads.manager_domains[:3])}.", "", "ads_txt"
        )
    return item(
        _P, "managerdomain", title, "manual", "O ads.txt não declara parceiro.",
        "Se uma empresa gerencia a sua monetização, declare MANAGERDOMAIN. Se não há parceiro, não há o que fazer.",
        "ads_txt",
    )


def privacy_text_item(privacy_item: dict, page: Page | None, facts: PageFacts) -> dict:
    title = "Privacidade cita fornecedores e cookies"
    fix = "Diga na política quais terceiros exibem anúncios, que usam cookies e como o visitante recusa."
    if page is None or not page.ok:
        outside = page is None and privacy_item["estado"] == "atencao"
        if privacy_item["estado"] == "nao_verificado" or outside or (page and page.error_kind == "offsite"):
            return unread(_P, "privacidade_fornecedores", title, "A política não pôde ser lida.", "privacy_content")
        return item(
            _P, "privacidade_fornecedores", title, "problema",
            "Não há política de privacidade no site para ler.", fix, "privacy_content",
        )
    cookies = "cookie" in facts.text
    vendors = any(word in facts.text for word in _VENDOR_WORDS)
    if cookies and vendors:
        state, evidence = "ok", "O texto fala em cookies e em terceiros. Confira se descreve o que o site usa."
    else:
        absent = [name for name, found in (("cookies", cookies), ("terceiros ou fornecedores", vendors)) if not found]
        state, evidence = "atencao", f"O texto não fala em {' nem em '.join(absent)}."
    return item(_P, "privacidade_fornecedores", title, state, evidence, fix, "privacy_content")


def europe_item(home: Page, facts: PageFacts) -> dict:
    title = "Consentimento para a Europa (sinal de TCF)"
    fix = "Para tráfego da Europa, use uma plataforma certificada pelo Google e integrada ao TCF."
    if not home.ok:
        return unread(_P, "consentimento_europa", title, f"A página inicial {home.why}.", "cmp")
    if has_signal(facts, TCF_SIGNALS):
        state, evidence = "ok", "Há sinal de plataforma com TCF na página inicial."
    elif has_signal(facts, CONSENT_SIGNALS):
        state, evidence = "atencao", "Há aviso de consentimento, mas sem sinal de TCF no HTML."
    else:
        state, evidence = "atencao", "Nenhum sinal de plataforma de consentimento no HTML."
    return item(_P, "consentimento_europa", title, state, evidence, fix, "cmp")


def manual_items() -> list[dict]:
    specs = (
        (
            "cmp_certificada", "Plataforma de consentimento certificada", "cmp",
            "O nome da sua plataforma está na lista de certificadas do Google.",
        ),
        (
            "trafego", "Origem e qualidade do tráfego", "invalid_traffic",
            "Você sabe de onde vêm as visitas e não compra tráfego de fonte que não conhece.",
        ),
        (
            "central", "Central de políticas da conta", "policy_center",
            "Não há aviso aberto na central de políticas.",
        ),
        (
            "politicas_ad_manager", "Políticas de editores no Ad Manager", "gam_policies",
            "O site atende às políticas de editores que valem no Ad Manager.",
        ),
    )
    return [
        item(
            _P, key, title, "manual", "Máquina não confere: depende da sua conta ou de julgamento.",
            f"Confira: {check}", source,
        )
        for key, title, source, check in specs
    ]
