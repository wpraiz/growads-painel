"use client";

/** Diagnóstico: Security, Ads, AdSense e AdX do site conectado, só pelo que a página pública mostra. */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DiagnosticResults } from "@/components/DiagnosticResults";
import { EmptyState, Loading, Notice, PageHeader } from "@/components/states";
import { errorText } from "@/lib/api-error";
import { downloadDiagnostic, getDiagnostics, runDiagnostic, type DiagnosticSite } from "@/lib/diagnostics";

type Loaded =
    | { state: "loading" }
    | { state: "error"; message: string }
    | { state: "ready"; sites: DiagnosticSite[]; cooldown: number };

function when(iso: string): string {
    return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

/** Quanto falta para poder rodar de novo, em minutos; libera sozinho. */
function useWaitMinutes(until: number): number {
    const [now, setNow] = useState(0);
    useEffect(() => {
        const tick = () => setNow(Date.now());
        const first = setTimeout(tick, 0);
        const timer = setInterval(tick, 5000);
        return () => {
            clearTimeout(first);
            clearInterval(timer);
        };
    }, [until]);
    if (!until || (now && now >= until)) return 0;
    return now ? Math.ceil((until - now) / 60000) : 1;
}

function Panel({ sites, cooldown, onChanged }: { sites: DiagnosticSite[]; cooldown: number; onChanged: () => Promise<void> }) {
    const [url, setUrl] = useState(sites[0].url);
    const [authorized, setAuthorized] = useState(false);
    const [running, setRunning] = useState(false);
    const [error, setError] = useState("");
    const [waitUntil, setWaitUntil] = useState<Record<string, number>>({});

    const site = sites.find((s) => s.url === url) ?? sites[0];
    const run = site.last_run;

    useEffect(() => {
        const timer = setTimeout(() => {
            setWaitUntil(Object.fromEntries(sites.map((s) => [s.url, s.retry_after ? Date.now() + s.retry_after * 1000 : 0])));
        }, 0);
        return () => clearTimeout(timer);
    }, [sites]);
    const wait = useWaitMinutes(waitUntil[site.url] ?? 0);

    const start = async (event: React.FormEvent) => {
        event.preventDefault();
        setRunning(true);
        setError("");
        try {
            await runDiagnostic(site.url, authorized);
        } catch (cause) {
            setError(errorText(cause, "Não foi possível rodar o diagnóstico."));
        }
        await onChanged();
        setRunning(false);
    };

    const exportRun = async () => {
        setError("");
        try {
            await downloadDiagnostic(site.url);
        } catch (cause) {
            setError(errorText(cause, "Não foi possível exportar."));
        }
    };

    return (
        <>
            <form onSubmit={start} className="mb-8 space-y-3 rounded-lg p-4" style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}>
                <div>
                    <label htmlFor="diagnostic-site" className="mb-1 block text-sm font-medium">Site</label>
                    <select id="diagnostic-site" className="b2b-select w-full max-w-xl" value={site.url} onChange={(e) => { setUrl(e.target.value); setError(""); }}>
                        {sites.map((s) => <option key={s.url} value={s.url}>{s.url}</option>)}
                    </select>
                </div>
                <label className="flex min-h-10 cursor-pointer items-center gap-3 text-sm">
                    <input type="checkbox" className="h-5 w-5 shrink-0 accent-[var(--brand-primary)]" checked={authorized} onChange={(e) => setAuthorized(e.target.checked)} />
                    Este site é meu ou tenho autorização para conferir
                </label>
                <div className="flex flex-wrap items-center gap-2">
                    <button type="submit" disabled={!authorized || running || wait > 0} className="b2b-button-primary disabled:cursor-not-allowed disabled:opacity-60">
                        {running ? "Conferindo" : run ? "Rodar de novo" : "Rodar diagnóstico"}
                    </button>
                    {run && (
                        <button type="button" onClick={exportRun} className="b2b-button-secondary">Exportar em Markdown</button>
                    )}
                </div>
                <p className="text-xs" style={{ color: "var(--text-muted)" }} aria-live="polite">
                    {wait > 0 && !running
                        ? `Nova rodada neste site em ${wait} min.`
                        : `Só leitura, até 25 requisições, uma rodada por site a cada ${Math.round(cooldown / 60)} minutos.`}
                </p>
                {error && <Notice title={error} />}
            </form>

            {running && <Loading label="Conferindo o site. Pode levar até meio minuto." />}
            {!running && !run && (
                <EmptyState title="Nenhuma rodada ainda">
                    Marque a confirmação e rode. O resultado mostra a evidência de cada item, como resolver e a fonte.
                </EmptyState>
            )}
            {!running && run && (
                <>
                    <p className="mb-3 text-sm" style={{ color: "var(--text-muted)" }}>
                        Última rodada: {when(run.gerado_em)}, com {run.requisicoes} requisições. Não há nota: um pilar
                        todo em ok não garante aprovação em programa nenhum.
                    </p>
                    <DiagnosticResults run={run} />
                </>
            )}
        </>
    );
}

export default function DiagnosticsPage() {
    const [data, setData] = useState<Loaded>({ state: "loading" });

    const load = useCallback(
        () =>
            getDiagnostics()
                .then((body) => setData({ state: "ready", sites: body.sites, cooldown: body.cooldown_seconds }))
                .catch((error) => setData({ state: "error", message: errorText(error, "Não foi possível ler o diagnóstico.") })),
        [],
    );

    useEffect(() => {
        load();
    }, [load]);

    return (
        <div className="mx-auto max-w-4xl p-4 md:p-8">
            <PageHeader title="Diagnóstico" description="Security, Ads, AdSense e AdX do site conectado." />

            {data.state === "loading" && <Loading label="Lendo o site conectado" />}
            {data.state === "error" && (
                <Notice
                    title={data.message}
                    action={<button type="button" onClick={() => { setData({ state: "loading" }); load(); }} className="b2b-button-secondary">Tentar de novo</button>}
                />
            )}
            {data.state === "ready" && data.sites.length === 0 && (
                <EmptyState title="Conecte um site para rodar o diagnóstico" action={<Link href="/sites" className="ga-touch b2b-button-primary">Conecte seu site</Link>}>
                    O diagnóstico só roda em site conectado aqui e com a conexão testada.
                </EmptyState>
            )}
            {data.state === "ready" && data.sites.length > 0 && (
                <Panel sites={data.sites} cooldown={data.cooldown} onChanged={load} />
            )}
        </div>
    );
}
