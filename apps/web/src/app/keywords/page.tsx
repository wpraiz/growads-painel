"use client";

/**
 * Palavras-chave: consulta a DataForSEO (opcional, pela rota do painel) e leva
 * a escolhida para o assistente de artigo.
 */

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { EmptyState, Loading, Notice, PageHeader } from "@/components/states";
import { authFetch } from "@/lib/auth-fetch";
import { errorText } from "@/lib/api-error";

type Mode = "search_volume" | "keyword_suggestions" | "domain_keywords";

interface KeywordResult {
    keyword: string;
    search_volume?: number | null;
    competition?: string | null;
    competition_index?: number | null;
    cpc?: number | null;
    url?: string;
}

const MODES: { id: Mode; label: string; field: string; placeholder: string }[] = [
    { id: "search_volume", label: "Volume de busca", field: "Palavras-chave, separadas por vírgula", placeholder: "horta em casa, adubo caseiro" },
    { id: "keyword_suggestions", label: "Sugestões", field: "Palavra-chave de partida", placeholder: "horta em casa" },
    { id: "domain_keywords", label: "Palavras de um domínio", field: "Domínio", placeholder: "exemplo.com.br" },
];

const COMPETITION: Record<string, string> = { LOW: "Baixa", MEDIUM: "Média", HIGH: "Alta" };
const RECENT_KEY = "ga-keyword-searches";

function readRecent(): { query: string; mode: Mode }[] {
    if (typeof window === "undefined") return [];
    try {
        const value = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
        return Array.isArray(value) ? value.slice(0, 6) : [];
    } catch {
        return [];
    }
}

function toCsv(rows: KeywordResult[]): string {
    // aspas dobradas e sem fórmula no começo, para abrir em planilha com segurança
    const text = (value: string) => `"${value.replace(/"/g, '""').replace(/^([=+\-@])/, "'$1")}"`;
    return [
        "Palavra-chave,Volume,Concorrência,Índice,CPC (US$)",
        ...rows.map((r) =>
            [text(r.keyword), r.search_volume ?? "", COMPETITION[r.competition ?? ""] ?? "", r.competition_index ?? "", r.cpc ?? ""].join(","),
        ),
    ].join("\n");
}

export default function KeywordsPage() {
    const router = useRouter();
    const [mode, setMode] = useState<Mode>("search_volume");
    const [query, setQuery] = useState("");
    const [results, setResults] = useState<KeywordResult[] | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [recent, setRecent] = useState<{ query: string; mode: Mode }[] | null>(null);
    const current = MODES.find((m) => m.id === mode) ?? MODES[0];
    const searches = recent ?? [];

    const search = async (text: string, searchMode: Mode) => {
        const value = text.trim();
        if (!value) return;
        setLoading(true);
        setError("");
        setResults(null);
        try {
            const body =
                searchMode === "search_volume"
                    ? { action: searchMode, keywords: value.split(",").map((k) => k.trim()).filter(Boolean) }
                    : searchMode === "keyword_suggestions"
                      ? { action: searchMode, keyword: value, limit: 50 }
                      : { action: searchMode, domain: value, limit: 100 };
            const response = await authFetch("/api/keywords/search", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.success) throw new Error(data.error || "A pesquisa não respondeu.");
            setResults(data.results ?? []);
            const next = [{ query: value, mode: searchMode }, ...readRecent().filter((r) => r.query !== value || r.mode !== searchMode)].slice(0, 6);
            localStorage.setItem(RECENT_KEY, JSON.stringify(next));
            setRecent(next);
        } catch (err) {
            setError(errorText(err, "A pesquisa não foi concluída."));
        } finally {
            setLoading(false);
        }
    };

    const download = () => {
        if (!results?.length) return;
        const url = URL.createObjectURL(new Blob([toCsv(results)], { type: "text/csv;charset=utf-8" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = "palavras-chave.csv";
        link.click();
        URL.revokeObjectURL(url);
    };

    const create = (keyword: string) => router.push(`/planner/new?keyword=${encodeURIComponent(keyword)}`);

    return (
        <div className="mx-auto max-w-4xl p-4 md:p-8">
            <PageHeader title="Palavras-chave" description="Volume, concorrência e CPC pela DataForSEO, com a chave que você configurar no painel." />

            <div role="group" aria-label="Tipo de pesquisa" className="mb-4 flex flex-wrap gap-2">
                {MODES.map((m) => (
                    <button
                        key={m.id}
                        type="button"
                        aria-pressed={mode === m.id}
                        onClick={() => setMode(m.id)}
                        className="b2b-button-secondary"
                        style={mode === m.id ? { borderColor: "var(--brand-primary)", color: "var(--brand-primary)" } : undefined}
                    >
                        {m.label}
                    </button>
                ))}
            </div>

            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    void search(query, mode);
                }}
                className="mb-4"
            >
                <label htmlFor="kw-query" className="mb-1 block text-sm font-medium">{current.field}</label>
                <div className="flex flex-wrap gap-2">
                    <input id="kw-query" className="b2b-input min-w-0 flex-1 basis-60" placeholder={current.placeholder} value={query} onChange={(e) => setQuery(e.target.value)} />
                    <button type="submit" disabled={loading || !query.trim()} className="b2b-button-primary disabled:opacity-60">
                        Pesquisar
                    </button>
                </div>
            </form>

            {recent === null ? (
                <button type="button" onClick={() => setRecent(readRecent())} className="mb-4 text-sm underline" style={{ color: "var(--text-muted)" }}>
                    Ver buscas recentes
                </button>
            ) : (
                <div className="mb-4 flex flex-wrap items-center gap-2">
                    {searches.length === 0 && <p className="text-sm" style={{ color: "var(--text-muted)" }}>Nenhuma busca neste navegador.</p>}
                    {searches.map((item) => (
                        <button
                            key={`${item.mode}:${item.query}`}
                            type="button"
                            className="b2b-button-secondary max-w-full"
                            onClick={() => {
                                setMode(item.mode);
                                setQuery(item.query);
                                void search(item.query, item.mode);
                            }}
                        >
                            <span className="truncate">{item.query}</span>
                        </button>
                    ))}
                </div>
            )}

            {loading && <Loading label="Consultando a DataForSEO" />}
            {error && <Notice tone="warning" title={error} />}
            {!loading && !error && results === null && (
                <EmptyState title="Pesquise uma palavra-chave">
                    Sem a chave da DataForSEO, a pesquisa não roda; você ainda pode criar o artigo direto em{" "}
                    <Link href="/planner/new" className="underline" style={{ color: "var(--brand-primary)" }}>Criar artigo</Link>.
                </EmptyState>
            )}
            {results?.length === 0 && <EmptyState title="Nada encontrado para esta busca" />}

            {results && results.length > 0 && (
                <>
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                            {results.length} resultado{results.length === 1 ? "" : "s"}
                        </p>
                        <button type="button" onClick={download} className="b2b-button-secondary">Baixar CSV</button>
                    </div>
                    <ul className="overflow-hidden rounded-lg" style={{ border: "1px solid var(--border-default)" }}>
                        {results.map((r, index) => (
                            <li key={`${r.keyword}-${index}`} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3" style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                                <div className="min-w-0 flex-1 basis-56">
                                    <p className="break-words text-sm font-semibold">{r.keyword}</p>
                                    <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs" style={{ color: "var(--text-muted)" }}>
                                        <div className="flex gap-1"><dt>Volume</dt><dd>{r.search_volume?.toLocaleString("pt-BR") ?? "sem dado"}</dd></div>
                                        <div className="flex gap-1">
                                            <dt>Concorrência</dt>
                                            <dd>{COMPETITION[r.competition ?? ""] ?? "sem dado"}{r.competition_index != null ? ` (${r.competition_index})` : ""}</dd>
                                        </div>
                                        <div className="flex gap-1"><dt>CPC</dt><dd>{r.cpc != null ? `US$ ${r.cpc.toFixed(2)}` : "sem dado"}</dd></div>
                                    </dl>
                                </div>
                                <button type="button" onClick={() => create(r.keyword)} className="b2b-button-secondary">
                                    Criar artigo
                                </button>
                            </li>
                        ))}
                    </ul>
                </>
            )}
        </div>
    );
}
