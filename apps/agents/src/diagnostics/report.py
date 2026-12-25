"""A rodada em Markdown. O que veio do site é tratado como texto, não como marcação."""

from datetime import datetime

from diagnostics.items import PILLAR_NAMES, PILLARS, STATE_NAMES


def _text(value: str) -> str:
    text = " ".join(str(value).split())
    for char in "\\`*_[]<>|#":
        text = text.replace(char, "\\" + char)
    # endereço solto não vira link
    return text.replace("://", "\\://")


def _when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M UTC")
    except ValueError:
        return iso


def to_markdown(run: dict) -> str:
    lines = [
        "# Diagnóstico · GrowAds Painel",
        "",
        f"- Site: {_text(run['site_url'])}",
        f"- Rodada: {_when(run['gerado_em'])}",
        f"- Requisições: {run['requisicoes']}",
        "",
        "Só o que a página pública mostrou nesta rodada. Não há nota, e um pilar todo em ok não garante "
        "aprovação em programa nenhum.",
    ]
    for pillar in PILLARS:
        summary = run["resumo"][pillar]
        lines += ["", f"## {PILLAR_NAMES[pillar]} · {summary['ok']} de {summary['verificaveis']} ok", ""]
        own = [i for i in run["itens"] if i["pilar"] == pillar]
        for entry in (i for i in own if i["estado"] != "manual"):
            lines.append(f"### {entry['titulo']} · {STATE_NAMES[entry['estado']]}")
            lines.append("")
            lines.append(f"- Evidência: {_text(entry['evidencia'])}")
            if entry["como_resolver"]:
                lines.append(f"- Como resolver: {_text(entry['como_resolver'])}")
            lines.append(f"- Fonte: <{entry['fonte_url']}>" if entry["fonte_url"] else "- Boa prática do projeto")
            lines.append("")
        manual = [i for i in own if i["estado"] == "manual"]
        if manual:
            lines += ["### Para conferir à mão", ""]
            for entry in manual:
                source = f" <{entry['fonte_url']}>" if entry["fonte_url"] else ""
                lines.append(f"- [ ] **{entry['titulo']}.** {_text(entry['como_resolver'])}{source}")
    return "\n".join(lines).rstrip() + "\n"
