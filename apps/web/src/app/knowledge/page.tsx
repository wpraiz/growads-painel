"use client";

/**
 * Marca e site: o que o gerador recebe sobre a marca e o que o site conectado
 * já publicou. Tudo aqui é lido ou gravado pela API.
 */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { EmptyState, Loading, Notice, PageHeader } from "@/components/states";
import { errorText } from "@/lib/api-error";
import { getBrandProfile, getSiteKnowledge, saveBrandProfile, type BrandProfile, type SiteKnowledgeResponse } from "@/lib/api";

type Load<T> = { state: "loading" } | { state: "error"; message: string } | { state: "ready"; data: T };

const EMPTY_BRAND: BrandProfile = {
    brand_name: "",
    tone_of_voice: "",
    target_audience: "",
    competitors: [],
    guidelines: "",
};

const label = "mb-1 block text-sm font-medium";

function BrandForm({ initial }: { initial: BrandProfile }) {
    const [brand, setBrand] = useState(initial);
    const [competitors, setCompetitors] = useState(initial.competitors.join(", "));
    const [saving, setSaving] = useState(false);
    const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

    const set = (key: keyof BrandProfile, value: string) => {
        setBrand((current) => ({ ...current, [key]: value }));
        setResult(null);
    };

    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        setSaving(true);
        setResult(null);
        try {
            await saveBrandProfile({
                ...brand,
                competitors: competitors.split(",").map((c) => c.trim()).filter(Boolean),
            });
            setResult({ ok: true, message: "Marca salva. As próximas gerações já usam estes dados." });
        } catch (error) {
            setResult({ ok: false, message: errorText(error, "Não foi possível salvar a marca.") });
        } finally {
            setSaving(false);
        }
    };

    return (
        <form onSubmit={submit} className="max-w-xl space-y-4">
            <div>
                <label htmlFor="brand-name" className={label}>Nome da marca</label>
                <input id="brand-name" className="b2b-input w-full" maxLength={100} value={brand.brand_name} onChange={(e) => set("brand_name", e.target.value)} />
            </div>
            <div>
                <label htmlFor="brand-tone" className={label}>Tom de voz</label>
                <input id="brand-tone" className="b2b-input w-full" maxLength={300} placeholder="Ex.: direto, didático, sem jargão" value={brand.tone_of_voice} onChange={(e) => set("tone_of_voice", e.target.value)} />
            </div>
            <div>
                <label htmlFor="brand-audience" className={label}>Público</label>
                <input id="brand-audience" className="b2b-input w-full" maxLength={500} placeholder="Para quem o site escreve" value={brand.target_audience} onChange={(e) => set("target_audience", e.target.value)} />
            </div>
            <div>
                <label htmlFor="brand-competitors" className={label}>Concorrentes (separados por vírgula)</label>
                <input id="brand-competitors" className="b2b-input w-full" value={competitors} onChange={(e) => { setCompetitors(e.target.value); setResult(null); }} />
            </div>
            <div>
                <label htmlFor="brand-guidelines" className={label}>Regras de escrita</label>
                <textarea id="brand-guidelines" className="b2b-input w-full" maxLength={2000} placeholder="O que sempre fazer e o que nunca fazer" value={brand.guidelines} onChange={(e) => set("guidelines", e.target.value)} />
            </div>
            {result && <Notice tone={result.ok ? "success" : "error"} title={result.message} />}
            <button type="submit" disabled={saving} className="b2b-button-primary disabled:opacity-60">
                {saving ? "Salvando" : "Salvar marca"}
            </button>
        </form>
    );
}

export default function KnowledgePage() {
    const [brand, setBrand] = useState<Load<BrandProfile>>({ state: "loading" });
    const [site, setSite] = useState<Load<SiteKnowledgeResponse>>({ state: "loading" });
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        let cancelled = false;
        getBrandProfile()
            .then((data) => {
                if (cancelled) return;
                setBrand({
                    state: "ready",
                    data: data.is_configured ? { ...EMPTY_BRAND, ...data, competitors: data.competitors ?? [] } : EMPTY_BRAND,
                });
            })
            .catch((error) => !cancelled && setBrand({ state: "error", message: errorText(error, "Não foi possível ler a marca.") }));
        getSiteKnowledge()
            .then((data) => !cancelled && setSite({ state: "ready", data }))
            .catch((error) => !cancelled && setSite({ state: "error", message: errorText(error, "Não foi possível ler o site.") }));
        return () => { cancelled = true; };
    }, [attempt]);

    const retry = useCallback(() => {
        setBrand({ state: "loading" });
        setSite({ state: "loading" });
        setAttempt((n) => n + 1);
    }, []);

    const retryButton = <button type="button" onClick={retry} className="b2b-button-secondary">Tentar de novo</button>;

    return (
        <div className="mx-auto max-w-4xl p-4 md:p-8">
            <PageHeader title="Marca e site" description="O que o gerador sabe sobre a marca e o que o site conectado já publicou." />

            <section aria-labelledby="brand-title" className="mb-10">
                <h2 id="brand-title" className="mb-3 text-base font-semibold">Marca</h2>
                {brand.state === "loading" && <Loading label="Lendo a marca" />}
                {brand.state === "error" && <Notice title={brand.message} action={retryButton} />}
                {brand.state === "ready" && <BrandForm initial={brand.data} />}
            </section>

            <section aria-labelledby="site-title">
                <h2 id="site-title" className="mb-3 text-base font-semibold">Publicado no site</h2>
                {site.state === "loading" && <Loading label="Lendo o site" />}
                {site.state === "error" && <Notice title={site.message} action={retryButton} />}
                {site.state === "ready" && !site.data.site_url && (
                    <EmptyState title="Nenhum site conectado" action={<Link href="/sites" className="ga-touch b2b-button-primary">Conecte seu site</Link>}>
                        Com o site conectado, os artigos novos podem apontar para o que você já publicou.
                    </EmptyState>
                )}
                {site.state === "ready" && site.data.site_url && site.data.total_articles === 0 && site.data.total_categories === 0 && (
                    <EmptyState title="Nada encontrado no site" action={retryButton}>
                        O painel não achou artigos nem categorias públicas em {site.data.site_url}. Confira se o site tem posts publicados e se o sitemap está aberto.
                    </EmptyState>
                )}
                {site.state === "ready" && (site.data.total_articles > 0 || site.data.total_categories > 0) && (
                    <div className="space-y-4">
                        <p className="break-all text-sm" style={{ color: "var(--text-muted)" }}>{site.data.site_url}</p>
                        {site.data.categories.length > 0 && (
                            <ul aria-label="Categorias" className="flex flex-wrap gap-2">
                                {site.data.categories.map((category) => (
                                    <li key={category.id} className="b2b-badge-neutral">{category.name} ({category.count})</li>
                                ))}
                            </ul>
                        )}
                        {site.data.articles.length > 0 && (
                            <ul className="overflow-hidden rounded-lg" style={{ border: "1px solid var(--border-default)" }}>
                                {site.data.articles.map((article) => (
                                    <li key={article.url} style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                                        <a href={article.url} target="_blank" rel="noopener noreferrer" className="ga-touch flex items-center px-4 py-3 text-sm hover:underline" style={{ color: "var(--text-primary)" }}>
                                            {article.title || article.url}
                                        </a>
                                    </li>
                                ))}
                            </ul>
                        )}
                    </div>
                )}
            </section>
        </div>
    );
}
