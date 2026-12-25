"use client";

import { useState, useCallback } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { EmptyState, Loading, Notice } from "@/components/states";
import {
    Plus,
    Search,
    LayoutList,
    Kanban,
    Calendar,
    Folder,
    Sparkles,
    FileText,
    Trash2,
    X, Zap,
    Layers,
    Loader2,
} from "lucide-react";
import { useArticles, type Article, type GenerationStatus, type GenerationType, type EditorialStatus } from "@/lib/ArticleContext";
import { getBenchmarks, getBrandProfile, publishToWordPress } from "@/lib/api";
import { ApiError, errorText } from "@/lib/api-error";
import { Modal } from "@/components/Modal";
import { publishRequest, publishedPatch } from "@/lib/article";
import { analyzeSeo } from "@/lib/seo-analyzer";

// ─── SEO Score Pill ─────────────────────────────────────────────

function SeoPill({ article }: { article: Article }) {
    if (article.generationStatus !== "generated" || !article.seoReview) return null;
    const { score } = analyzeSeo(article.htmlContent || "", article.keyword, article.seoReview, article.title);
    if (!score) return null;
    const cls = score >= 80 ? "seo-pill-high" : score >= 60 ? "seo-pill-mid" : "seo-pill-low";
    return <span className={cls} title="Mesma nota do editor: metade checagem da página, metade avaliação da IA">SEO {score}%</span>;
}

// ─── Skeleton Rows (loading state) ──────────────────────────────

function SkeletonRows() {
    return (
        <>
            {Array.from({ length: 5 }).map((_, i) => (
                <tr key={i} className="skeleton-row" style={{ display: "table-row" }}>
                    <td className="px-4 py-3 w-10">
                        <div className="skeleton sk-check" style={{ width: 14, height: 14, borderRadius: 3 }} />
                    </td>
                    <td className="px-4 py-3" style={{ width: 280 }}>
                        <div className="skeleton sk-title" style={{ width: `${60 + (i % 3) * 15}%`, height: 13 }} />
                    </td>
                    <td className="px-4 py-3">
                        <div className="skeleton sk-title" style={{ width: 100, height: 13 }} />
                    </td>
                    <td className="px-4 py-3">
                        <div className="skeleton sk-badge" style={{ width: 72, height: 20, borderRadius: 9999 }} />
                    </td>
                    <td className="px-4 py-3">
                        <div className="skeleton sk-badge" style={{ width: 80, height: 20, borderRadius: 9999 }} />
                    </td>
                    <td className="px-4 py-3" />
                    <td className="px-4 py-3" />
                </tr>
            ))}
        </>
    );
}

// ─── Badge Components ───────────────────────────────────────────

// Mapeamento de fase do pipeline para label PT-BR
const phaseLabels: Record<string, string> = {
    started: "Inicializando...",
    researching: "Pesquisando o assunto...",
    writing: "Escrevendo artigo...",
    reviewing: "Revisando SEO...",
    enriching: "Otimizando conteúdo...",
    processing: "Processando...",
    done: "Finalizando...",
};

function GenerationStatusBadge({ status, phase }: { status: GenerationStatus; phase?: string }) {
    const config: Record<GenerationStatus, { label: string; className: string; showLoader?: boolean }> = {
        idle: { label: "Pendente", className: "bg-[var(--bg-elevated)] text-[var(--text-muted)]" },
        generating: { label: "Gerando", className: "bg-amber-500/10 text-amber-400", showLoader: true },
        generated: { label: "Gerado", className: "bg-emerald-500/10 text-emerald-400" },
        failed: { label: "Interrompido", className: "bg-red-500/10 text-red-400" },
    };
    const item = config[status] || config.idle;
    const { label, className, showLoader } = item;
    return (
        <span className={`inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full ${className}`}>
            {showLoader && <Loader2 className="w-3 h-3 animate-spin" />}
            {status === "generating" && phase ? (phaseLabels[phase] || `${phase}...`) : label}
        </span>
    );
}

function GenerationTypeBadge({ type }: { type: GenerationType }) {
    if (type === "one_shot") return null; // o caso comum não precisa de selo
    const config: Record<Exclude<GenerationType, "one_shot">, { label: string; className: string }> = {
        two_steps: { label: "2 etapas", className: "bg-indigo-500/10 text-indigo-400" },
        refresh: { label: "Atualização", className: "bg-cyan-500/10 text-cyan-400" },
        linking: { label: "Links", className: "bg-orange-500/10 text-orange-400" },
        manual: { label: "Manual", className: "bg-[var(--bg-elevated)] text-[var(--text-muted)]" },
    };
    const item = config[type] || config.manual || { label: "Manual", className: "bg-[var(--bg-elevated)] text-[var(--text-muted)]" };
    const { label, className } = item;
    return <span className={`text-xs font-semibold px-2.5 py-1 rounded-full ${className}`}>{label}</span>;
}

function EditorialStatusBadge({ status, onClick }: { status: EditorialStatus; onClick?: (e: React.MouseEvent) => void }) {
    const config: Record<EditorialStatus, { label: string; className: string }> = {
        draft: { label: "Rascunho", className: "bg-[var(--bg-elevated)] text-[var(--text-secondary)]" },
        review: { label: "Revisão", className: "bg-amber-500/10 text-amber-400" },
        published: { label: "Publicado", className: "bg-emerald-500/10 text-emerald-400" },
    };
    const { label, className } = config[status] || config.draft;
    if (onClick) {
        return (
            <button
                onClick={onClick}
                className={`text-xs font-semibold px-2.5 py-1 rounded-full transition-opacity hover:opacity-80 cursor-pointer ${className}`}
                title="Clique para alterar status editorial"
            >
                {label}
            </button>
        );
    }
    return <span className={`text-xs font-semibold px-2.5 py-1 rounded-full ${className}`}>{label}</span>;
}

// ─── Template Modal ─────────────────────────────────────────────

interface TemplateOption {
    title: string;
    description: string;
    icon: React.ElementType;
    badge?: string;
    href?: string;
    action?: string;
}

const TEMPLATES: TemplateOption[] = [
    {
        title: "Gerar artigo com IA",
        description: "Informe a palavra-chave e o gerador escreve o rascunho.",
        icon: Sparkles,
        href: "/planner/new",
    },
    {
        title: "Começar em branco",
        description: "Comece com uma tela em branco.",
        icon: FileText,
        action: "blank",
    },
];

function ExploreTemplatesModal({ isOpen, onClose, onQuickDraft }: { isOpen: boolean; onClose: () => void; onQuickDraft: () => void }) {
    const router = useRouter();

    const handleTemplateClick = useCallback((template: TemplateOption) => {
        if (template.action === "blank") {
            onQuickDraft();
            onClose();
        } else if (template.href) {
            onClose();
            router.push(template.href);
        }
    }, [onQuickDraft, onClose, router]);

    if (!isOpen) return null;

    return (
        <Modal label="Escolha um modelo" onClose={onClose} className="max-w-2xl">
                <div className="flex items-center justify-between px-6 py-4" style={{ borderBottom: '1px solid var(--border-default)' }}>
                    <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Escolha um modelo</h2>
                    <button onClick={onClose} aria-label="Fechar" className="flex h-10 w-10 items-center justify-center" style={{ color: 'var(--text-muted)' }}>
                        <X className="w-5 h-5" />
                    </button>
                </div>
                <div className="p-6 grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {TEMPLATES.map((template) => (
                        <button
                            key={template.title}
                            onClick={() => handleTemplateClick(template)}
                            className={`relative flex items-start gap-3 p-4 rounded-lg transition-all text-left group ${template.href
                                ? "cursor-pointer"
                                : "opacity-50 cursor-not-allowed"
                                }`}
                            style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)' }}
                            disabled={!template.href && !template.action}
                        >
                            {template.badge && (
                                <span className="absolute top-3 right-3 text-[9px] font-bold bg-amber-500 text-black px-1.5 py-0.5 rounded">
                                    {template.badge}
                                </span>
                            )}
                            <div className="w-8 h-8 rounded-md flex items-center justify-center shrink-0 mt-0.5 transition-colors" style={{ background: 'var(--bg-surface)' }}>
                                <template.icon className="w-4 h-4" style={{ color: 'var(--text-muted)' }} />
                            </div>
                            <div className="flex-1 min-w-0">
                                <h3 className="text-sm font-medium transition-colors" style={{ color: 'var(--text-primary)' }}>
                                    {template.title}
                                </h3>
                                <p className="text-xs mt-1 leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                                    {template.description}
                                </p>
                            </div>
                        </button>
                    ))}
                </div>
        </Modal>
    );
}

// ─── Quick Create Modal (title only → generate) ────────────────

function QuickCreateModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
    const { addArticle, startGeneration } = useArticles();
    const [title, setTitle] = useState("");
    const [isCreating, setIsCreating] = useState(false);

    if (!isOpen) return null;

    const handleQuickCreate = async () => {
        const trimmed = title.trim();
        if (!trimmed) return;

        setIsCreating(true);

        try {
            const brandProfile = await getBrandProfile().catch(() => null);
            const id = crypto.randomUUID();

            const newArticle: Article = {
                id,
                title: trimmed,
                keyword: trimmed,
                generationStatus: "idle",
                generationType: "one_shot",
                editorialStatus: "draft",
                createdBy: "Você",
                createdAt: new Date().toISOString().split("T")[0],
                htmlContent: "",
            };

            await addArticle(newArticle);
            startGeneration(newArticle, "geral", brandProfile);

            setTitle("");
            onClose();
        } catch {
            // allow close anyway
        } finally {
            setIsCreating(false);
        }
    };

    return (
        <Modal label="Geração rápida" onClose={onClose} busy={isCreating} className="max-w-lg">
                <div className="flex items-center justify-between px-6 py-4" style={{ borderBottom: '1px solid var(--border-default)' }}>
                    <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>
                        <Sparkles className="w-5 h-5 inline-block mr-2" style={{ color: 'var(--brand-primary)' }} />
                        Geração rápida
                    </h2>
                    <button onClick={onClose} aria-label="Fechar" className="flex h-10 w-10 items-center justify-center" style={{ color: 'var(--text-muted)' }}>
                        <X className="w-5 h-5" />
                    </button>
                </div>
                <div className="p-6 space-y-4">
                    <div>
                        <label className="block text-sm font-medium mb-2" style={{ color: 'var(--text-secondary)' }}>
                            Sobre o que é o artigo?
                        </label>
                        <input
                            type="text"
                            value={title}
                            onChange={(e) => setTitle(e.target.value)}
                            onKeyDown={(e) => e.key === "Enter" && !isCreating && handleQuickCreate()}
                            className="b2b-input w-full"
                            placeholder="Ex: Como montar uma loja virtual em 2026"
                            disabled={isCreating}
                            data-autofocus
                        />
                        <p className="text-xs mt-2" style={{ color: 'var(--text-muted)' }}>
                            A IA vai pesquisar, planejar e escrever o artigo completo automaticamente.
                        </p>
                    </div>
                </div>
                <div className="px-6 py-4 flex justify-end gap-3" style={{ borderTop: '1px solid var(--border-default)', background: 'var(--bg-elevated)' }}>
                    <button
                        onClick={onClose}
                        disabled={isCreating}
                        className="b2b-button-secondary px-4 py-2 text-sm disabled:opacity-50"
                    >
                        Cancelar
                    </button>
                    <button
                        onClick={handleQuickCreate}
                        disabled={isCreating || !title.trim()}
                        className="b2b-button-primary px-4 py-2 text-sm flex items-center gap-2 disabled:opacity-50"
                    >
                        {isCreating ? (
                            <><Loader2 className="w-4 h-4 animate-spin" /> Criando...</>
                        ) : (
                            <><Sparkles className="w-4 h-4" /> Gerar artigo</>
                        )}
                    </button>
                </div>
        </Modal>
    );
}

// ─── Bulk Generation Modal ──────────────────────────────────────

function BulkGenerationModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
    const { addArticle, startBulk } = useArticles();
    const [inputList, setInputList] = useState("");
    const [folder, setFolder] = useState("");
    const [isGenerating, setIsGenerating] = useState(false);
    const [bulkError, setBulkError] = useState<string | null>(null);

    if (!isOpen) return null;

    const handleBulkSubmit = async () => {
        const lines = inputList.split("\n").map(l => l.trim()).filter(l => l);
        if (lines.length === 0) return;

        setIsGenerating(true);
        setBulkError(null);

        try {
            // Fetch brand profile once
            const brandProfile = await getBrandProfile().catch(() => null);

            // 1. Create all local records first
            const newArticles: Article[] = lines.map(line => {
                const isTitle = line.length > 30 || line.includes(" - ");
                const title = isTitle ? line : `Artigo sobre ${line}`;
                const keyword = isTitle ? "" : line;
                const id = crypto.randomUUID();

                return {
                    id,
                    title,
                    keyword,
                    generationStatus: "idle",
                    generationType: "one_shot",
                    editorialStatus: "draft",
                    createdBy: "Você",
                    createdAt: new Date().toISOString().split("T")[0],
                    htmlContent: "",
                    folder: folder || undefined,
                };
            });

            // 2. Add to local state
            await Promise.all(newArticles.map((a) => addArticle(a)));

            // 3. Trigger bulk generation in backend
            await startBulk(newArticles, "geral", brandProfile);

            setInputList("");
            setFolder("");
            onClose();
        } catch (err) {
            setBulkError(err instanceof Error ? err.message : "Erro ao criar artigos em lote. Tente novamente.");
        } finally {
            setIsGenerating(false);
        }
    };

    return (
        <Modal label="Criar em lote" onClose={onClose} busy={isGenerating} className="max-w-xl">
                <div className="flex items-center justify-between px-6 py-4" style={{ borderBottom: '1px solid var(--border-default)' }}>
                    <h2 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Criação em lote</h2>
                    <button onClick={onClose} disabled={isGenerating} aria-label="Fechar" className="flex h-10 w-10 items-center justify-center disabled:opacity-50" style={{ color: 'var(--text-muted)' }}>
                        <X className="w-5 h-5" />
                    </button>
                </div>
                <div className="p-6 space-y-4">
                    {bulkError && (
                        <div className="rounded-lg px-4 py-3 text-sm" role="alert" style={{ background: 'var(--error-bg)', color: 'var(--error)', border: '1px solid var(--error)' }}>
                            {bulkError}
                        </div>
                    )}
                    <div>
                        <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                            Títulos ou Palavras-chave (um por linha)
                        </label>
                        <textarea
                            value={inputList}
                            onChange={(e) => setInputList(e.target.value)}
                            className="b2b-input w-full h-40 resize-none font-mono text-sm"
                            placeholder={"Ex.:\nO que é SEO?\nComo criar uma estratégia de marketing\nFerramentas para produtividade"}
                            disabled={isGenerating}
                        />
                        <p className="text-xs mt-1.5" style={{ color: 'var(--text-muted)' }}>
                            Você pode inserir até 50 linhas de uma vez. Cada linha gerará um artigo.
                        </p>
                    </div>

                    <div>
                        <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                            Pasta (opcional)
                        </label>
                        <input
                            type="text"
                            value={folder}
                            onChange={(e) => setFolder(e.target.value)}
                            className="b2b-input w-full"
                            placeholder="Ex: Blog de Tecnologia"
                            disabled={isGenerating}
                        />
                    </div>
                </div>
                <div className="px-6 py-4 flex justify-end gap-3" style={{ borderTop: '1px solid var(--border-default)', background: 'var(--bg-elevated)' }}>
                    <button
                        onClick={onClose}
                        disabled={isGenerating}
                        className="b2b-button-secondary px-4 py-2 text-sm disabled:opacity-50"
                    >
                        Cancelar
                    </button>
                    <button
                        onClick={handleBulkSubmit}
                        disabled={isGenerating || !inputList.trim()}
                        className="b2b-button-primary px-4 py-2 text-sm flex items-center gap-2 disabled:opacity-50"
                    >
                        {isGenerating ? (
                            <>
                                <Loader2 className="w-4 h-4 animate-spin" /> Adicionando à fila...
                            </>
                        ) : (
                            <>
                                <Plus className="w-4 h-4" /> Gerar {inputList.split("\n").filter(l => l.trim()).length || 0} artigos
                            </>
                        )}
                    </button>
                </div>
        </Modal>
    );
}

// ─── View Tabs ──────────────────────────────────────────────────

type ViewMode = "list" | "board" | "calendar";

function ViewTabs({ active, onChange }: { active: ViewMode; onChange: (v: ViewMode) => void }) {
    const tabs: { id: ViewMode; label: string; icon: React.ElementType }[] = [
        { id: "list", label: "Lista", icon: LayoutList },
        { id: "board", label: "Quadro", icon: Kanban },
        { id: "calendar", label: "Calendário", icon: Calendar },
    ];

    return (
        <div className="flex items-center rounded-lg p-0.5" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
            {tabs.map((tab) => (
                <button
                    key={tab.id}
                    onClick={() => onChange(tab.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition-all"
                    style={{
                        background: active === tab.id ? 'var(--bg-elevated)' : 'transparent',
                        color: active === tab.id ? 'var(--text-primary)' : 'var(--text-muted)',
                    }}

                >
                    <tab.icon className="w-3.5 h-3.5" />
                    {tab.label}
                </button>
            ))}
        </div>
    );
}

// ─── Main Planner Page ──────────────────────────────────────────

export default function PlannerPage() {
    const router = useRouter();
    const { articles, addArticle, deleteArticle, updateArticle, getArticleById, sendInTurn, startGeneration, isLoading, loadError, reload } = useArticles();
    const confirmDelete = useCallback((article: Article) => {
        if (window.confirm(`Excluir o artigo "${article.title}"? Ele sai do painel; o que já foi para o WordPress continua lá.`)) {
            deleteArticle(article.id);
        }
    }, [deleteArticle]);

    const handleQuickDraft = useCallback(() => {
        const id = crypto.randomUUID();
        addArticle({
            id,
            title: "Artigo sem título",
            keyword: "",
            generationStatus: "idle",
            generationType: "manual",
            editorialStatus: "draft",
            createdBy: "Você",
            createdAt: new Date().toISOString().split("T")[0],
            htmlContent: "",
        });
        router.push(`/editor/${id}`);
    }, [addArticle, router]);

    const handleInstantGenerate = useCallback(async (article: Article) => {
        let defaultNiche = "tecnologia";
        try {
            const data = await getBenchmarks(); const niches = Array.isArray(data) ? data : data.niches;
            if (niches.length > 0) defaultNiche = niches[0].niche_name;
        } catch { /* use tech */ }
        let brand = null;
        try { brand = await getBrandProfile(); } catch { /* no brand */ }
        startGeneration(article, defaultNiche, brand);
        router.push(`/editor/${article.id}`);
    }, [router, startGeneration]);

    const [viewMode, setViewMode] = useState<ViewMode>("list");
    const [showTemplateModal, setShowTemplateModal] = useState(false);
    const [showBulkModal, setShowBulkModal] = useState(false);
    const [showQuickCreate, setShowQuickCreate] = useState(false);
    const [selectedArticles, setSelectedArticles] = useState<Set<string>>(new Set());
    const [searchQuery, setSearchQuery] = useState("");
    const [statusFilter, setStatusFilter] = useState<string>("all");
    const [batchPublishing, setBatchPublishing] = useState(false);
    const [batchResult, setBatchResult] = useState<{ success: number; live: number; failed: number; total: number; reason?: string; warnings: number } | null>(null);

    // ─── Publicação em lote ───
    const handleBatchPublish = useCallback(async () => {
        const eligible = articles.filter(
            (a) => selectedArticles.has(a.id) && a.generationStatus === "generated" && a.htmlContent
        );
        if (eligible.length === 0) return;

        setBatchPublishing(true);
        setBatchResult(null);
        let success = 0;
        let live = 0;
        let failed = 0;
        let warnings = 0;
        let reason = "";

        for (const { id } of eligible) {
            try {
                // Um envio por artigo de cada vez: se o editor está enviando este, o lote espera e atualiza o mesmo post.
                const result = await sendInTurn(id, async () => {
                    // O artigo como está na vez dele: com o lote andando, a pessoa pode tê-lo editado ou enviado pelo editor.
                    const article = getArticleById(id);
                    if (!article?.htmlContent || article.generationStatus !== "generated") return null;
                    // O mesmo pedido do editor: sem o post e o site, o WordPress ganharia um segundo post.
                    const sent = await publishToWordPress(publishRequest(article, article.htmlContent, "draft"));
                    updateArticle(id, publishedPatch(article, sent, getArticleById(id)?.metadata));
                    return sent;
                });
                if (!result) {
                    failed++;
                    reason = "O artigo mudou durante o envio: foi apagado ou está sendo gerado de novo.";
                    continue;
                }
                success++;
                if (result.warnings?.length) warnings++;
            } catch (err) {
                // Post no ar ou agendado não volta a rascunho por um envio em lote: fica como está.
                if (err instanceof ApiError && (err.code === "WP_POST_IS_LIVE" || err.code === "WP_POST_IS_SCHEDULED")) {
                    live++;
                    continue;
                }
                failed++;
                reason = errorText(err, "Não foi possível publicar.");
            }
        }

        setBatchPublishing(false);
        setBatchResult({ success, live, failed, total: eligible.length, reason, warnings });
        setSelectedArticles(new Set());
    }, [articles, selectedArticles, updateArticle, getArticleById, sendInTurn]);

    // ─── Calendar State ───
    const [currentMonth, setCurrentMonth] = useState(() => {
        const d = new Date();
        return new Date(d.getFullYear(), d.getMonth(), 1);
    });

    const goToPrevMonth = () => {
        setCurrentMonth(new Date(currentMonth.getFullYear(), currentMonth.getMonth() - 1, 1));
    };

    const goToNextMonth = () => {
        setCurrentMonth(new Date(currentMonth.getFullYear(), currentMonth.getMonth() + 1, 1));
    };

    const getCalendarDays = () => {
        const year = currentMonth.getFullYear();
        const month = currentMonth.getMonth();
        const firstDay = new Date(year, month, 1).getDay(); // 0 = Sun
        const daysInMonth = new Date(year, month + 1, 0).getDate();
        const daysInPrevMonth = new Date(year, month, 0).getDate();

        const days = [];

        // Prev month days
        for (let i = 0; i < firstDay; i++) {
            const d = daysInPrevMonth - firstDay + i + 1;
            days.push({
                day: d,
                dateStr: `${year}-${String(month === 0 ? 12 : month).padStart(2, '0')}-${String(d).padStart(2, '0')}`,
                isCurrentMonth: false,
            });
        }

        // Current month days
        for (let i = 1; i <= daysInMonth; i++) {
            days.push({
                day: i,
                dateStr: `${year}-${String(month + 1).padStart(2, '0')}-${String(i).padStart(2, '0')}`,
                isCurrentMonth: true,
            });
        }

        // Next month days to fill 42 slots (6 rows)
        const remaining = 42 - days.length;
        for (let i = 1; i <= remaining; i++) {
            days.push({
                day: i,
                dateStr: `${year}-${String(month === 11 ? 1 : month + 2).padStart(2, '0')}-${String(i).padStart(2, '0')}`,
                isCurrentMonth: false,
            });
        }

        return days;
    };

    const calendarDays = getCalendarDays();
    const monthNames = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];

    // ─── Filtered Articles ───
    const filteredArticles = articles.filter((a) => {
        const matchesSearch =
            !searchQuery ||
            a.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
            a.keyword.toLowerCase().includes(searchQuery.toLowerCase());
        const matchesStatus =
            statusFilter === "all" || a.generationStatus === statusFilter;
        return matchesSearch && matchesStatus;
    });

    const toggleArticle = (id: string) => {
        setSelectedArticles((prev) => {
            const next = new Set(prev);
            if (next.has(id)) next.delete(id);
            else next.add(id);
            return next;
        });
    };

    const toggleAll = () => {
        if (selectedArticles.size === filteredArticles.length) {
            setSelectedArticles(new Set());
        } else {
            setSelectedArticles(new Set(filteredArticles.map((a) => a.id)));
        }
    };

    const clearSelection = () => setSelectedArticles(new Set());

    // ─── Editorial status cycle: draft → review → published → draft ───
    const cycleEditorialStatus = (articleId: string, current: EditorialStatus) => {
        const next: Record<EditorialStatus, EditorialStatus> = {
            draft: "review",
            review: "published",
            published: "draft",
        };
        updateArticle(articleId, { editorialStatus: next[current] });
    };

    // ─── Unique folders for dynamic filter ───
    const uniqueStatuses = Array.from(new Set(articles.map((a) => a.generationStatus)));

    return (
        <div className="flex flex-col h-full">
            {/* ─── Bulk Action Bar ─── */}
            {selectedArticles.size > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 md:px-8 animate-in slide-in-from-top-2" style={{ background: 'var(--brand-primary-light)', borderBottom: '1px solid var(--border-default)' }}>
                    <span className="text-sm" style={{ color: 'var(--text-secondary)' }}>
                        <strong style={{ color: 'var(--text-primary)' }}>{selectedArticles.size}</strong> artigo{selectedArticles.size > 1 ? "s" : ""} selecionado{selectedArticles.size > 1 ? "s" : ""}
                    </span>
                    <div className="flex items-center gap-2">
                        <button
                            onClick={handleBatchPublish}
                            disabled={batchPublishing || !articles.some((a) => selectedArticles.has(a.id) && a.generationStatus === "generated" && a.htmlContent)}
                            className="b2b-button-primary px-3 py-1.5 text-xs flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                            {batchPublishing && <Loader2 className="w-3 h-3 animate-spin" />}
                            {batchPublishing ? "Publicando..." : "Publicar em lote"}
                        </button>
                        <button
                            onClick={clearSelection}
                            disabled={batchPublishing}
                            className="b2b-button-secondary px-3 py-1.5 text-xs flex items-center gap-1"
                        >
                            <X className="w-3 h-3" /> Limpar
                        </button>
                    </div>
                </div>
            )}

            {/* ─── Batch Publish Result Banner ─── */}
            {batchResult && (
                <div
                    role="status"
                    className="flex items-center justify-between gap-3 px-4 py-2.5 md:px-8"
                    style={{
                        background: batchResult.failed + batchResult.live === 0 ? "var(--success-bg)" : "var(--warning-bg)",
                        borderBottom: "1px solid var(--border-default)",
                    }}
                >
                    <span className="text-sm" style={{ color: batchResult.failed + batchResult.live === 0 ? "var(--success)" : "var(--warning)" }}>
                        {batchResult.success} de {batchResult.total} enviado{batchResult.total === 1 ? "" : "s"} ao WordPress como rascunho.
                        {batchResult.live > 0 && (batchResult.live === 1
                            ? " 1 já está publicado ou agendado no site e ficou como está: para atualizar, abra o artigo."
                            : ` ${batchResult.live} já estão publicados ou agendados no site e ficaram como estão: para atualizar, abra cada artigo.`)}
                        {batchResult.failed > 0 && ` ${batchResult.failed} não ${batchResult.failed === 1 ? "foi" : "foram"}: ${batchResult.reason}`}
                        {batchResult.warnings > 0 && ` ${batchResult.warnings} com aviso: abra o artigo para ver.`}
                    </span>
                    <button
                        onClick={() => setBatchResult(null)}
                        className="p-1 rounded hover:opacity-70"
                        aria-label="Fechar notificação"
                    >
                        <X className="w-3.5 h-3.5" style={{ color: 'var(--text-tertiary)' }} />
                    </button>
                </div>
            )}

            {/* ─── Header ─── */}
            <div className="px-4 py-4 md:px-8 md:py-6" style={{ borderBottom: '1px solid var(--border-default)' }}>
                <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
                    <h1 className="text-xl font-semibold" style={{ color: 'var(--text-primary)' }}>Artigos</h1>
                    <div className="flex flex-wrap items-center gap-2">
                        <button
                            onClick={() => setShowQuickCreate(true)}
                            className="b2b-button-secondary px-3.5 py-2 text-sm flex items-center gap-2"
                            title="Gera o artigo só a partir de um título"
                        >
                            <Sparkles className="w-3.5 h-3.5" style={{ color: 'var(--brand-primary)' }} />
                            Geração rápida
                        </button>
                        <button
                            onClick={() => setShowBulkModal(true)}
                            className="b2b-button-secondary px-3.5 py-2 text-sm flex items-center gap-2"
                        >
                            <Layers className="w-3.5 h-3.5" />
                            Criar em lote
                        </button>
                        <button
                            onClick={() => setShowTemplateModal(true)}
                            className="b2b-button-primary px-3.5 py-2 text-sm flex items-center gap-2"
                        >
                            <Plus className="w-4 h-4" />
                            Criar artigo
                        </button>
                    </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3">
                    <ViewTabs active={viewMode} onChange={setViewMode} />
                    <div className="flex flex-wrap items-center gap-2">
                        <div className="b2b-search-wrapper w-full sm:w-56">
                            <Search className="w-4 h-4" />
                            <input
                                type="text"
                                placeholder="Buscar artigos..."
                                aria-label="Buscar artigos"
                                value={searchQuery}
                                onChange={(e) => setSearchQuery(e.target.value)}
                            />
                        </div>
                        <select
                            value={statusFilter}
                            onChange={(e) => setStatusFilter(e.target.value)}
                            className="b2b-select"
                            aria-label="Filtrar por status"
                        >
                            <option value="all">Todos os artigos</option>
                            {uniqueStatuses.map((s) => (
                                <option key={s} value={s}>
                                    {{ idle: "Pendente", generating: "Gerando", generated: "Gerado", failed: "Interrompido" }[s]}
                                </option>
                            ))}
                        </select>
                    </div>
                </div>
            </div>

            {/* ─── Content Views ─── */}
            <div className="flex-1 overflow-auto">
                {viewMode === "list" && (
                    <div className="hidden overflow-x-auto xl:block">
                        <table className="w-full">
                            <thead>
                                <tr className="text-left" style={{ borderBottom: '1px solid var(--border-default)' }}>
                                    <th className="w-10 px-4 py-3 align-middle">
                                        <div className="flex items-center justify-center">
                                            <input
                                                type="checkbox"
                                                checked={selectedArticles.size === filteredArticles.length && filteredArticles.length > 0}
                                                onChange={toggleAll}
                                                aria-label="Selecionar todos"
                                                className="w-3.5 h-3.5 rounded" style={{ accentColor: 'var(--brand-primary)' }}
                                            />
                                        </div>
                                    </th>
                                    <th className="px-4 py-3 text-xs font-semibold" style={{ color: 'var(--text-muted)', width: '280px', maxWidth: '280px' }}>
                                        Título do artigo
                                    </th>
                                    <th className="px-4 py-3 text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
                                        Palavra-chave
                                    </th>
                                    <th className="px-4 py-3 text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
                                        Status da geração
                                    </th>
                                    <th className="px-4 py-3 text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
                                        Status editorial
                                    </th>
                                    <th className="px-4 py-3 text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
                                        Pasta
                                    </th>
                                    <th className="px-4 py-3 text-right text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
                                        Ações
                                    </th>
                                </tr>
                            </thead>
                            <tbody>
                                {/* ─── Skeleton loading state ─── */}
                                {isLoading && <SkeletonRows />}

                                {!isLoading && filteredArticles.map((article) => {
                                    // Determinar classe de borda por status editorial
                                    const rowBorderClass =
                                        article.generationStatus === "generating"
                                            ? "article-row-generating"
                                            : article.editorialStatus === "published"
                                                ? "article-row-published"
                                                : "article-row-draft";

                                    return (
                                    <tr
                                        key={article.id}
                                        onClick={() => router.push(`/editor/${article.id}`)}
                                        className={`transition-colors group cursor-pointer ${rowBorderClass}`}
                                        style={{
                                            borderBottom: '1px solid var(--border-default)',
                                        }}
                                    >
                                        <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                                            <input
                                                type="checkbox"
                                                checked={selectedArticles.has(article.id)}
                                                onChange={() => toggleArticle(article.id)}
                                                aria-label={`Selecionar ${article.title || article.keyword}`}
                                                className="w-3.5 h-3.5 rounded" style={{ accentColor: 'var(--brand-primary)' }}
                                            />
                                        </td>
                                        <td className="px-4 py-3" style={{ maxWidth: '280px' }}>
                                            <div>
                                                {/* Título prominente e bold */}
                                                <span className="text-sm font-semibold block truncate" style={{ color: 'var(--text-primary)' }} title={article.title}>
                                                    {article.title}
                                                </span>
                                                {/* Progresso de geração com barra animada e fase */}
                                                {article.generationStatus === "generating" && (
                                                    <div className="mt-1.5 space-y-1">
                                                        <div className="generation-progress-bar" />
                                                        {article.currentPhase && (
                                                            <span className="text-xs font-medium" style={{ color: 'var(--warning)' }}>
                                                                {phaseLabels[article.currentPhase] || `${article.currentPhase}...`}
                                                            </span>
                                                        )}
                                                    </div>
                                                )}
                                                {article.generationStatus === "failed" && (
                                                    <div className="flex items-center gap-1.5 mt-1.5">
                                                        <span className="text-xs text-red-400/80 max-w-[200px] truncate" title={article.errorMessage || "Geração interrompida"}>
                                                            {article.errorMessage || "Geração interrompida"}
                                                        </span>
                                                    </div>
                                                )}
                                                {/* SEO score como pill colorido */}
                                                <div className="mt-1 empty:hidden">
                                                    <SeoPill article={article} />
                                                </div>
                                            </div>
                                        </td>
                                        <td className="px-4 py-3">
                                            <span className="text-xs max-w-[250px] truncate block" style={{ color: 'var(--text-muted)' }}>
                                                {article.keyword}
                                            </span>
                                        </td>
                                        <td className="px-4 py-3">
                                            <GenerationStatusBadge status={article.generationStatus} phase={article.currentPhase} />
                                        </td>
                                        <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                                            <EditorialStatusBadge status={article.editorialStatus} onClick={(e) => { e.stopPropagation(); cycleEditorialStatus(article.id, article.editorialStatus); }} />
                                        </td>
                                        <td className="px-4 py-3">
                                            {article.folder ? (
                                                <span className="flex items-center gap-1.5 text-xs" style={{ color: 'var(--text-muted)' }}>
                                                    <Folder className="w-3.5 h-3.5" />
                                                    {article.folder}
                                                </span>
                                            ) : (
                                                <span style={{ color: 'var(--text-muted)' }}>--</span>
                                            )}
                                        </td>
                                        <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                                            <div className="flex items-center justify-end gap-1">
                                                
                                                {(article.generationStatus === "idle" || article.generationStatus === "failed") && article.keyword && (
                                                    <button
                                                        onClick={(e) => { e.stopPropagation(); handleInstantGenerate(article); }}
                                                        className="p-1.5 rounded-md transition-all hover:scale-110"
                                                        style={{ background: "var(--warning-bg)", color: "var(--warning)" }}
                                                        title="Gerar agora" aria-label="Gerar agora"
                                                    >
                                                        <Zap className="w-3.5 h-3.5 fill-current" />
                                                    </button>
                                                )}                                            <button
                                                    onClick={() => router.push(`/editor/${article.id}`)}
                                                    className="p-1.5 rounded-md transition-opacity hover:bg-black/10 dark:hover:bg-white/10"
                                                    title="Abrir artigo" aria-label="Abrir artigo"
                                                >
                                                    <FileText className="w-4 h-4" style={{ color: 'var(--text-muted)' }} />
                                                </button>
                                                <button
                                                    onClick={() => confirmDelete(article)}
                                                    className="p-1.5 rounded-md transition-opacity hover:bg-black/10 dark:hover:bg-white/10"
                                                    title="Excluir artigo" aria-label="Excluir artigo"
                                                >
                                                    <Trash2 className="w-4 h-4" style={{ color: 'var(--error)' }} />
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}

                {viewMode === "list" && !isLoading && filteredArticles.length > 0 && (
                    <ul className="xl:hidden">
                        {filteredArticles.map((article) => (
                            <li key={article.id} className="flex items-center gap-2 px-4 md:px-8" style={{ borderBottom: '1px solid var(--border-default)' }}>
                                <Link href={`/editor/${article.id}`} className="ga-touch min-w-0 flex-1 py-3">
                                    <span className="block break-words text-sm font-semibold">{article.title}</span>
                                    <span className="mt-1 flex flex-wrap items-center gap-2">
                                        <GenerationStatusBadge status={article.generationStatus} phase={article.currentPhase} />
                                        <EditorialStatusBadge status={article.editorialStatus} />
                                        <SeoPill article={article} />
                                    </span>
                                </Link>
                                {(article.generationStatus === "idle" || article.generationStatus === "failed") && article.keyword && (
                                    <button type="button" onClick={() => void handleInstantGenerate(article)} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md" style={{ background: "var(--warning-bg)", color: "var(--warning)" }} title="Gerar agora" aria-label={`Gerar agora: ${article.title}`}>
                                        <Zap className="h-4 w-4 fill-current" />
                                    </button>
                                )}
                                <button type="button" onClick={() => confirmDelete(article)} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md" aria-label={`Excluir ${article.title}`}>
                                    <Trash2 className="h-4 w-4" style={{ color: 'var(--error)' }} />
                                </button>
                            </li>
                        ))}
                    </ul>
                )}

                {viewMode === "board" && (
                    <div className="p-6 grid grid-cols-1 md:grid-cols-3 gap-4 h-full">
                        {(["idle", "generating", "generated"] as GenerationStatus[]).map((status) => {
                            const statusArticles = filteredArticles.filter((a) => status === "idle" ? (a.generationStatus === "idle" || a.generationStatus === "failed") : a.generationStatus === status);
                            const labels: Record<string, string> = {
                                idle: "Pendente",
                                generating: "Gerando",
                                generated: "Gerado",
                            };
                            const colors: Record<string, { bg: string; border: string; text: string; dot: string }> = {
                                idle: { bg: "var(--bg-surface)", border: "var(--border-default)", text: "var(--text-muted)", dot: "var(--text-muted)" },
                                generating: { bg: "var(--warning-bg)", border: "rgba(245, 158, 11, 0.25)", text: "var(--warning)", dot: "var(--warning)" },
                                generated: { bg: "var(--success-bg)", border: "rgba(22, 163, 74, 0.25)", text: "var(--success)", dot: "var(--success)" },
                            };
                            const c = colors[status];
                            return (
                                <div key={status} className="rounded-xl flex flex-col" style={{ background: c.bg, border: `1px solid ${c.border}` }}>
                                    <div className="px-4 py-3 flex items-center justify-between" style={{ borderBottom: `1px solid ${c.border}` }}>
                                        <div className="flex items-center gap-2">
                                            <span className="w-2 h-2 rounded-full" style={{ background: c.dot }} />
                                            <span className="text-xs font-semibold" style={{ color: c.text }}>
                                                {labels[status]}
                                            </span>
                                        </div>
                                        <span className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>{statusArticles.length}</span>
                                    </div>
                                    <div className="flex-1 p-3 space-y-2 overflow-auto">
                                        {statusArticles.map((article) => (
                                            <div
                                                key={article.id}
                                                onClick={() => router.push(`/editor/${article.id}`)}
                                                className="w-full cursor-pointer text-left p-3 rounded-lg transition-all group"
                                                style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)' }}
                                            >
                                                <Link href={`/editor/${article.id}`} onClick={(e) => e.stopPropagation()} className="ga-touch block text-sm font-medium line-clamp-2" style={{ color: 'var(--text-primary)' }}>
                                                    {article.title}
                                                </Link>
                                                {article.generationStatus === "generating" && article.currentPhase && (
                                                    <div className="flex items-center gap-1.5 mt-1">
                                                        <Loader2 className="w-3 h-3 animate-spin text-amber-400" />
                                                        <span className="text-xs text-amber-400/80">
                                                            {phaseLabels[article.currentPhase] || `${article.currentPhase}...`}
                                                        </span>
                                                    </div>
                                                )}
                                                {article.generationStatus === "failed" && (
                                                    <p className="text-xs text-red-400/80 mt-1 line-clamp-1" title={article.errorMessage}>
                                                        {article.errorMessage || "Geração interrompida"}
                                                    </p>
                                                )}
                                                <div className="flex items-center gap-2 mt-2" onClick={(e) => e.stopPropagation()}>
                                                    <GenerationTypeBadge type={article.generationType} />
                                                    <EditorialStatusBadge status={article.editorialStatus} onClick={(e) => { e.stopPropagation(); cycleEditorialStatus(article.id, article.editorialStatus); }} />
                                                </div>
                                                <div className="flex items-center justify-between mt-2 pt-2 border-t" style={{ borderColor: 'var(--border-default)' }}>
                                                    {article.folder ? (
                                                        <span className="flex items-center gap-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                                                            <Folder className="w-3 h-3" /> {article.folder}
                                                        </span>
                                                    ) : (
                                                        <span />
                                                    )}
                                                    <div className="flex items-center gap-1 " onClick={(e) => e.stopPropagation()}>
                                                        
                                                        {(article.generationStatus === "idle" || article.generationStatus === "failed") && article.keyword && (
                                                            <button
                                                                onClick={(e) => { e.stopPropagation(); handleInstantGenerate(article); }}
                                                                className="p-1 rounded transition-all hover:scale-110"
                                                                style={{ background: "var(--warning-bg)", color: "var(--warning)" }}
                                                                title="Gerar agora" aria-label="Gerar agora"
                                                            >
                                                                <Zap className="w-3 h-3 fill-current" />
                                                            </button>
                                                        )}                                                    <button
                                                            onClick={(e) => { e.stopPropagation(); confirmDelete(article); }}
                                                            className="p-1 rounded hover:bg-black/10 dark:hover:bg-white/10"
                                                            title="Excluir" aria-label="Excluir"
                                                        >
                                                            <Trash2 className="w-3.5 h-3.5" style={{ color: 'var(--error)' }} />
                                                        </button>
                                                    </div>
                                                </div>
                                            </div>
                                        ))}
                                        {statusArticles.length === 0 && (
                                            <p className="text-xs text-center py-6" style={{ color: 'var(--text-muted)' }}>Nenhum artigo</p>
                                        )}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}

                {viewMode === "calendar" && (
                    <div className="flex h-full flex-col overflow-x-auto p-4 md:p-6">
                        <div className="flex items-center justify-between mb-4">
                            <h2 className="text-lg font-semibold capitalize" style={{ color: 'var(--text-primary)' }}>
                                {monthNames[currentMonth.getMonth()]} {currentMonth.getFullYear()}
                            </h2>
                            <div className="flex gap-2">
                                <button onClick={goToPrevMonth} className="p-1.5 rounded-md transition-colors hover:bg-black/10 dark:hover:bg-white/10" style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)' }} aria-label="Mês anterior">
                                    &lt;
                                </button>
                                <button onClick={goToNextMonth} className="p-1.5 rounded-md transition-colors hover:bg-black/10 dark:hover:bg-white/10" style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)' }} aria-label="Próximo mês">
                                    &gt;
                                </button>
                            </div>
                        </div>
                        <div className="grid grid-cols-7 gap-1 flex-1">
                            {["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"].map(d => (
                                <div key={d} className="p-2 text-center text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
                                    {d}
                                </div>
                            ))}

                            {calendarDays.map((calDay, i) => {
                                const dayArticles = filteredArticles.filter(a => a.createdAt.startsWith(calDay.dateStr));
                                return (
                                    <div key={i} className={`min-h-[100px] p-2 border rounded-md transition-colors ${calDay.isCurrentMonth ? '' : 'opacity-40'}`} style={{ borderColor: 'var(--border-subtle)', background: 'var(--bg-surface)' }}>
                                        <span className={`text-xs font-medium ${calDay.isCurrentMonth ? 'text-primary' : ''}`} style={{ color: calDay.isCurrentMonth ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                                            {calDay.day}
                                        </span>
                                        <div className="mt-1 flex flex-col gap-1 overflow-y-auto max-h-[80px] custom-scrollbar">
                                            {dayArticles.map(article => (
                                                <button
                                                    key={article.id}
                                                    onClick={(e) => { e.stopPropagation(); router.push(`/editor/${article.id}`); }}
                                                    className="w-full text-left p-1.5 rounded transition-colors text-xs font-semibold truncate group"
                                                    style={{
                                                        background: article.generationStatus === 'generated' ? 'var(--success-bg)' : article.generationStatus === 'generating' ? 'var(--warning-bg)' : 'var(--bg-elevated)',
                                                        color: article.generationStatus === 'generated' ? 'var(--success)' : article.generationStatus === 'generating' ? 'var(--warning)' : 'var(--text-primary)',
                                                        border: `1px solid ${article.generationStatus === 'generated' ? 'rgba(22, 163, 74, 0.25)' : article.generationStatus === 'generating' ? 'rgba(245, 158, 11, 0.25)' : 'var(--border-default)'}`
                                                    }}
                                                    title={article.title}
                                                >
                                                    {article.title}
                                                </button>
                                            ))}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                )}

                {/* Pagination (List view only) */}
                {viewMode === "list" && filteredArticles.length > 0 && (
                    <div className="px-8 py-4 text-sm" style={{ borderTop: '1px solid var(--border-default)', color: 'var(--text-muted)' }}>
                        <span>Mostrando {filteredArticles.length} artigo{filteredArticles.length !== 1 ? "s" : ""}</span>
                    </div>
                )}

                {isLoading && viewMode === "list" && (
                    <div className="xl:hidden"><Loading label="Lendo os artigos" /></div>
                )}
                {!isLoading && loadError && (
                    <div className="p-4 md:p-8">
                        <Notice title={loadError} action={<button type="button" onClick={reload} className="b2b-button-secondary">Tentar de novo</button>} />
                    </div>
                )}
                {!isLoading && !loadError && articles.length === 0 && viewMode === "list" && (
                    <div className="p-4 md:p-8">
                        <EmptyState title="Nenhum artigo ainda" action={<button type="button" onClick={() => setShowTemplateModal(true)} className="b2b-button-primary">Criar artigo</button>}>
                            Os artigos que você gerar ou escrever aparecem aqui.
                        </EmptyState>
                    </div>
                )}
                {!isLoading && !loadError && articles.length > 0 && filteredArticles.length === 0 && viewMode === "list" && (
                    <div className="p-4 md:p-8">
                        <EmptyState
                            title="Nenhum artigo com este filtro"
                            action={<button type="button" onClick={() => { setSearchQuery(""); setStatusFilter("all"); }} className="b2b-button-secondary">Limpar filtros</button>}
                        />
                    </div>
                )}
            </div>

            {/* ─── Quick Create Modal ─── */}
            <QuickCreateModal
                isOpen={showQuickCreate}
                onClose={() => setShowQuickCreate(false)}
            />

            {/* ─── Template Modal ─── */}
            <ExploreTemplatesModal
                isOpen={showTemplateModal}
                onClose={() => setShowTemplateModal(false)}
                onQuickDraft={handleQuickDraft}
            />

            {/* ─── Bulk Modal ─── */}
            <BulkGenerationModal
                isOpen={showBulkModal}
                onClose={() => setShowBulkModal(false)}
            />
        </div>
    );
}
