/** A rodada na tela: progresso por pilar, itens com evidência e a lista para conferir à mão. */

import { AlertTriangle, CheckCircle2, CircleHelp, ListChecks, XCircle, type LucideIcon } from "lucide-react";
import { PILLARS, type DiagnosticItem, type DiagnosticRun, type ItemState, type PillarSummary } from "@/lib/diagnostics";

const STATES: Record<ItemState, { label: string; icon: LucideIcon; color: string; order: number }> = {
    problema: { label: "Problema", icon: XCircle, color: "var(--error)", order: 0 },
    atencao: { label: "Atenção", icon: AlertTriangle, color: "var(--warning)", order: 1 },
    nao_verificado: { label: "Não verificado", icon: CircleHelp, color: "var(--info)", order: 2 },
    ok: { label: "Ok", icon: CheckCircle2, color: "var(--success)", order: 3 },
    manual: { label: "Conferir à mão", icon: ListChecks, color: "var(--text-muted)", order: 4 },
};

// singular e plural de cada contagem
const COUNTED = [
    ["problema", "problema", "problemas"],
    ["atencao", "atenção", "atenções"],
    ["nao_verificado", "não verificado", "não verificados"],
] as const;

export function counts(summary: PillarSummary): string {
    const parts: string[] = COUNTED.filter(([state]) => summary[state] > 0).map(
        ([state, one, many]) => `${summary[state]} ${summary[state] > 1 ? many : one}`,
    );
    if (summary.manual > 0) parts.push(`${summary.manual} à mão`);
    return parts.join(", ");
}

export function Progress({ name, summary }: { name: string; summary: PillarSummary }) {
    const percent = summary.verificaveis ? Math.round((summary.ok / summary.verificaveis) * 100) : 0;
    return (
        <div
            role="progressbar"
            aria-label={`Progresso de ${name}`}
            aria-valuemin={0}
            aria-valuemax={summary.verificaveis}
            aria-valuenow={summary.ok}
            aria-valuetext={`${summary.ok} de ${summary.verificaveis} ok`}
            className="h-1.5 overflow-hidden rounded-full"
            style={{ background: "var(--bg-muted)" }}
        >
            <div className="h-full rounded-full" style={{ width: `${percent}%`, background: "var(--success)" }} />
        </div>
    );
}

function Source({ url }: { url: string }) {
    if (!url) {
        return <span className="text-xs" style={{ color: "var(--text-muted)" }}>Boa prática do projeto</span>;
    }
    return (
        <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="ga-touch inline-flex items-center text-xs font-semibold underline"
            style={{ color: "var(--brand-primary)" }}
        >
            Ler a fonte
        </a>
    );
}

function Item({ item }: { item: DiagnosticItem }) {
    const state = STATES[item.estado];
    const Icon = state.icon;
    return (
        <li className="px-4 py-3" style={{ borderTop: "1px solid var(--border-subtle)" }} data-estado={item.estado}>
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                <h3 className="text-sm font-semibold">{item.titulo}</h3>
                <span className="inline-flex items-center gap-1 text-xs font-semibold" style={{ color: state.color }}>
                    <Icon size={14} aria-hidden="true" />
                    {state.label}
                </span>
            </div>
            <p className="mt-1 text-sm break-words [overflow-wrap:anywhere]" style={{ color: "var(--text-secondary)" }}>
                {item.evidencia}
            </p>
            {item.como_resolver && (
                <p className="mt-1.5 text-sm break-words [overflow-wrap:anywhere]" style={{ color: "var(--text-muted)" }}>
                    <span className="font-semibold">{item.estado === "manual" ? "O que olhar: " : "Como resolver: "}</span>
                    {item.como_resolver.replace(/^Confira: /, "")}
                </p>
            )}
            <div className="mt-1">
                <Source url={item.fonte_url} />
            </div>
        </li>
    );
}

export function DiagnosticResults({ run }: { run: DiagnosticRun }) {
    return (
        <>
            <nav aria-label="Progresso por pilar" className="grid grid-cols-2 gap-3 md:grid-cols-4">
                {PILLARS.map(({ id, name }) => {
                    const summary = run.resumo[id];
                    return (
                        <a
                            key={id}
                            href={`#pilar-${id}`}
                            className="ga-touch block rounded-lg p-3"
                            style={{
                                background: summary.completo ? "var(--success-bg)" : "var(--bg-surface)",
                                border: `1px solid ${summary.completo ? "var(--success)" : "var(--border-default)"}`,
                            }}
                        >
                            <span className="block text-sm font-semibold">{name}</span>
                            <span className="mb-2 block text-xs" style={{ color: "var(--text-muted)" }}>
                                {summary.ok} de {summary.verificaveis} ok
                            </span>
                            <Progress name={name} summary={summary} />
                        </a>
                    );
                })}
            </nav>

            {PILLARS.map(({ id, name }) => {
                const summary = run.resumo[id];
                const items = run.itens.filter((item) => item.pilar === id);
                const checked = items
                    .filter((item) => item.estado !== "manual")
                    .sort((a, b) => STATES[a.estado].order - STATES[b.estado].order);
                const manual = items.filter((item) => item.estado === "manual");
                return (
                    <section
                        key={id}
                        id={`pilar-${id}`}
                        aria-labelledby={`titulo-${id}`}
                        className="mt-8 overflow-hidden rounded-lg"
                        style={{ border: `1px solid ${summary.completo ? "var(--success)" : "var(--border-default)"}` }}
                    >
                        <header className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3" style={{ background: "var(--bg-surface)" }}>
                            <h2 id={`titulo-${id}`} className="text-base font-semibold">{name}</h2>
                            <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                                {summary.ok} de {summary.verificaveis} ok{counts(summary) && ` · ${counts(summary)}`}
                            </p>
                        </header>
                        {summary.completo && (
                            <div className="animate-scaleIn flex items-start gap-3 px-4 py-4" style={{ background: "var(--success-bg)" }}>
                                <CheckCircle2 size={28} aria-hidden="true" className="shrink-0" style={{ color: "var(--success)" }} />
                                <p className="text-sm">
                                    <span className="block font-semibold" style={{ color: "var(--success)" }}>
                                        {name} fechado: tudo o que a máquina confere está ok.
                                    </span>
                                    <span style={{ color: "var(--text-secondary)" }}>
                                        {summary.manual > 0
                                            ? "Falta a sua parte: a lista para conferir à mão, abaixo."
                                            : "Rode de novo depois de mudar tema, plugin ou hospedagem."}
                                    </span>
                                </p>
                            </div>
                        )}
                        <ul>
                            {checked.map((item) => <Item key={item.id} item={item} />)}
                        </ul>
                        {manual.length > 0 && (
                            <>
                                <h3 className="px-4 py-2 text-xs font-semibold uppercase tracking-wide" style={{ background: "var(--bg-surface)", borderTop: "1px solid var(--border-default)", color: "var(--text-muted)" }}>
                                    Para conferir à mão
                                </h3>
                                <ul>
                                    {manual.map((item) => <Item key={item.id} item={item} />)}
                                </ul>
                            </>
                        )}
                    </section>
                );
            })}
        </>
    );
}
