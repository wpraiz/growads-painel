"use client";

/** No Início: o progresso dos quatro pilares na última rodada de diagnóstico do site. */

import Link from "next/link";
import { useEffect, useState } from "react";
import { counts, Progress } from "@/components/DiagnosticResults";
import { Loading, Notice } from "@/components/states";
import { errorText } from "@/lib/api-error";
import { getDiagnostics, PILLARS, type DiagnosticRun } from "@/lib/diagnostics";

type State =
    | { state: "loading" }
    | { state: "error"; message: string }
    | { state: "ready"; run: DiagnosticRun | null };

export function PillarCards({ siteUrl }: { siteUrl: string }) {
    const [result, setResult] = useState<State>({ state: "loading" });

    useEffect(() => {
        let cancelled = false;
        getDiagnostics()
            .then(({ sites }) => {
                const site = sites.find((s) => s.url === siteUrl.trim().replace(/\/+$/, ""));
                if (!cancelled) setResult({ state: "ready", run: site?.last_run ?? null });
            })
            .catch((error) => {
                if (!cancelled) setResult({ state: "error", message: errorText(error, "Não foi possível ler o diagnóstico.") });
            });
        return () => {
            cancelled = true;
        };
    }, [siteUrl]);

    return (
        <section aria-labelledby="pillars-title" className="mb-8">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="pillars-title" className="text-base font-semibold">Diagnóstico do site</h2>
                {result.state === "ready" && result.run && (
                    <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                        Última rodada em {new Date(result.run.gerado_em).toLocaleDateString("pt-BR")}
                    </p>
                )}
            </div>

            {result.state === "loading" && <Loading label="Lendo o diagnóstico" />}
            {result.state === "error" && <Notice title={result.message} />}
            {result.state === "ready" && !result.run && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg p-4" style={{ border: "1px dashed var(--border-strong)", background: "var(--bg-surface)" }}>
                    <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
                        Security, Ads, AdSense e AdX ainda não foram conferidos neste site.
                    </p>
                    <Link href="/diagnostico" className="ga-touch b2b-button-secondary">Rodar diagnóstico</Link>
                </div>
            )}
            {result.state === "ready" && result.run && (
                <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    {PILLARS.map((pillar) => {
                        const summary = result.run!.resumo[pillar.id];
                        return (
                            <li key={pillar.id}>
                                <Link
                                    href="/diagnostico"
                                    className="flex h-full flex-col gap-2 rounded-lg p-4"
                                    style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}
                                >
                                    <span className="text-sm font-semibold">{pillar.name}</span>
                                    <span className="text-lg font-semibold">
                                        {summary.ok} de {summary.verificaveis} ok
                                    </span>
                                    <Progress name={pillar.name} summary={summary} />
                                    <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                                        {counts(summary) || "Nada pendente"}
                                    </span>
                                </Link>
                            </li>
                        );
                    })}
                </ul>
            )}
        </section>
    );
}
