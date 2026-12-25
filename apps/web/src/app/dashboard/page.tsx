"use client";

/** Início: o site conectado, o diagnóstico, o próximo passo e os artigos recentes. */

import Link from "next/link";
import { PillarCards } from "@/components/PillarCards";
import { EmptyState, Loading, Notice, PageHeader } from "@/components/states";
import { useArticles } from "@/lib/ArticleContext";
import { useSite } from "@/lib/use-site";

const STATUS_LABEL = {
    generating: "Gerando",
    failed: "Geração interrompida",
    published: "Publicado",
    review: "Em revisão",
    draft: "Rascunho",
} as const;

export default function HomePage() {
    const { articles, isLoading, loadError, reload } = useArticles();
    const site = useSite();

    const published = articles.filter((a) => a.editorialStatus === "published").length;
    const generating = articles.filter((a) => a.generationStatus === "generating").length;
    const recent = [...articles]
        .sort((a, b) => (b.updatedAt || b.createdAt).localeCompare(a.updatedAt || a.createdAt))
        .slice(0, 6);

    return (
        <div className="mx-auto max-w-4xl p-4 md:p-8">
            <PageHeader
                title="Início"
                action={<Link href="/planner/new" className="ga-touch b2b-button-primary">Criar artigo</Link>}
            />

            <section aria-label="Site conectado" className="mb-8">
                {site.state === "loading" && <Loading label="Lendo o site conectado" />}
                {site.state === "error" && (
                    <Notice title={site.message} action={<button type="button" onClick={site.reload} className="b2b-button-secondary">Tentar de novo</button>} />
                )}
                {site.state === "ready" && !site.site && (
                    <EmptyState title="Conecte seu site" action={<Link href="/sites" className="ga-touch b2b-button-primary">Conectar site WordPress</Link>}>
                        O painel precisa do endereço do WordPress e de uma senha de aplicativo para publicar o que você escrever aqui.
                    </EmptyState>
                )}
                {site.state === "ready" && site.site && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg p-4" style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}>
                        <div className="min-w-0">
                            <p className="text-sm" style={{ color: "var(--text-muted)" }}>Site conectado</p>
                            <p className="break-all text-base font-semibold">{site.site.wp_url}</p>
                        </div>
                        <Link href="/sites" className="ga-touch b2b-button-secondary">Ver conexão</Link>
                    </div>
                )}
            </section>

            {site.state === "ready" && site.site && <PillarCards siteUrl={site.site.wp_url} />}

            <section aria-labelledby="recent-title">
                <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                    <h2 id="recent-title" className="text-base font-semibold">Artigos recentes</h2>
                    {!isLoading && !loadError && articles.length > 0 && (
                        <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                            {articles.length} no total, {published} publicado{published === 1 ? "" : "s"}
                            {generating > 0 ? `, ${generating} em geração` : ""}
                        </p>
                    )}
                </div>

                {isLoading && <Loading label="Lendo os artigos" />}
                {!isLoading && loadError && (
                    <Notice title={loadError} action={<button type="button" onClick={reload} className="b2b-button-secondary">Tentar de novo</button>} />
                )}
                {!isLoading && !loadError && recent.length === 0 && (
                    <EmptyState title="Nenhum artigo ainda" action={<Link href="/planner/new" className="ga-touch b2b-button-secondary">Criar o primeiro artigo</Link>}>
                        Os artigos que você gerar ou escrever aparecem aqui.
                    </EmptyState>
                )}
                {!isLoading && !loadError && recent.length > 0 && (
                    <ul className="overflow-hidden rounded-lg" style={{ border: "1px solid var(--border-default)" }}>
                        {recent.map((article) => {
                            const status =
                                article.generationStatus === "generating" ? "generating"
                                : article.generationStatus === "failed" ? "failed"
                                : article.editorialStatus;
                            return (
                                <li key={article.id} style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                                    <Link href={`/editor/${article.id}`} className="ga-touch flex items-center justify-between gap-3 px-4 py-3">
                                        <span className="min-w-0 truncate text-sm font-medium">{article.title || article.keyword}</span>
                                        <span className="shrink-0 text-xs" style={{ color: status === "failed" ? "var(--error)" : "var(--text-muted)" }}>
                                            {STATUS_LABEL[status]}
                                        </span>
                                    </Link>
                                </li>
                            );
                        })}
                    </ul>
                )}
            </section>
        </div>
    );
}
