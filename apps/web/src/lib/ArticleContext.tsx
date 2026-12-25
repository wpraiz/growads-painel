"use client";

import {
    createContext,
    useContext,
    useState,
    useCallback,
    useEffect,
    useRef,
    useMemo,
    type ReactNode,
} from "react";
import {
    generateArticle,
    pollTaskStatus,
    listTasks,
    startBulkGeneration,
    getArticles,
    createArticle,
    updateArticleAPI,
    deleteArticleAPI,
    getBrandProfile,
    GenerationInterrupted,
    type SSEEvent,
    type BrandProfile,
    type ArticleRequest,
    type Article,
    type GenerationStatus,
    type GenerationType,
    type EditorialStatus,
    type SeoReview
} from "@/lib/api";

export type { Article, EditorialStatus, GenerationStatus, GenerationType, SeoReview };
import { ApiError, errorText } from "@/lib/api-error";
import { hasText } from "@/lib/article";
import { createAutosave } from "@/lib/autosave";
import { useAuth } from "@/lib/AuthContext";

interface ArticleContextValue {
    articles: Article[];
    addArticle: (article: Article) => void;
    updateArticle: (id: string, updates: Partial<Article>) => void;
    deleteArticle: (id: string) => void;
    startGeneration: (article: Article, niche?: string, brandProfile?: BrandProfile | null, options?: { intent?: "informational" | "transactional" | "navigational"; tone?: string; secondaryKeywords?: string[]; model?: string; max_words?: number }) => void;
    startBulk: (articles: Article[], niche?: string, brandProfile?: BrandProfile | null) => Promise<void>;
    /** O artigo como está agora. Para ler no meio de um trabalho demorado, fora da renderização. */
    getArticleById: (id: string) => Article | undefined;
    /** Um envio ao WordPress por artigo de cada vez: o segundo espera o primeiro terminar antes de começar. */
    sendInTurn: <T>(id: string, send: () => Promise<T>) => Promise<T>;
    isLoading: boolean;
    /** por que a lista não veio; nulo quando veio */
    loadError: string | null;
    reload: () => void;
}

// ─── Context ────────────────────────────────────────────────────

const ArticleContext = createContext<ArticleContextValue | null>(null);

export function useArticles() {
    const ctx = useContext(ArticleContext);
    if (!ctx) throw new Error("useArticles must be used within ArticleProvider");
    return ctx;
}

function reportSaveError(error: unknown) {
    // 404 durante a geração: o artigo ainda está sendo criado
    if (!(error instanceof ApiError && error.status === 404)) {
        console.error("Failed to update article in backend:", error);
    }
}

/** Marca salva, para a geração que não recebeu uma na chamada. */
async function savedBrand(): Promise<BrandProfile | undefined> {
    try {
        const brand = await getBrandProfile();
        return brand.is_configured ? brand : undefined;
    } catch {
        return undefined;
    }
}

export function ArticleProvider({ children }: { children: ReactNode }) {
    const [articles, setArticles] = useState<Article[]>([]);
    const [loaded, setLoaded] = useState<{ owner: string | null; error: string | null }>({ owner: null, error: null });
    const [attempt, setAttempt] = useState(0);
    const abortRefs = useRef<Map<string, AbortController>>(new Map());
    const { profileId } = useAuth();
    const isLoading = profileId !== null && loaded.owner !== profileId;
    const [autosave] = useState(() => createAutosave((id, html, init) => {
        // o navegador só leva um pedido de saída (keepalive) até 64 KiB
        const keepalive = Boolean(init?.keepalive) && html.length < 30_000;
        updateArticleAPI(id, { htmlContent: html }, { keepalive }).catch(reportSaveError);
    }));

    useEffect(() => {
        const flush = () => autosave.flush({ keepalive: true });
        window.addEventListener("pagehide", flush);
        return () => window.removeEventListener("pagehide", flush);
    }, [autosave]);

    // ─── Lista de artigos, sempre da API ─────────────────────────
    useEffect(() => {
        if (!profileId) return;
        let cancelled = false;
        getArticles()
            .then((data) => {
                if (cancelled) return;
                setArticles(data);
                setLoaded({ owner: profileId, error: null });
            })
            .catch((error) => {
                if (cancelled) return;
                setArticles([]);
                setLoaded({ owner: profileId, error: errorText(error, "Não foi possível ler os artigos.") });
            });
        return () => { cancelled = true; };
    }, [profileId, attempt]);

    const reload = useCallback(() => {
        setLoaded({ owner: null, error: null });
        setAttempt((n) => n + 1);
    }, []);

    // ─── CRUD operations ─────────────────────────────────────────

    const addArticle = useCallback(async (article: Article) => {
        // Optimistic update
        setArticles((prev) => {
            const exists = prev.find(a => a.id === article.id);
            if (exists) return prev.map(a => a.id === article.id ? article : a);
            return [article, ...prev];
        });

        // Persist to backend
        if (profileId) {
            try {
                await createArticle(article);
            } catch (error) {
                console.error("Failed to create article in backend:", error);
            }
        }
    }, [profileId]);

    // O artigo como está agora, para quem lê no meio de um trabalho demorado (o envio ao WordPress):
    // a lista de quando o trabalho começou já pode ter mudado.
    const latest = useRef(articles);
    useEffect(() => {
        latest.current = articles;
    }, [articles]);
    const getArticleById = useCallback((id: string) => latest.current.find((a) => a.id === id), []);

    // Um envio ao WordPress por artigo de cada vez. O segundo espera o primeiro terminar e só então
    // lê o artigo, já com o post que o primeiro criou: sem isso, editor e lote criavam dois posts.
    const sending = useRef(new Map<string, Promise<unknown>>());
    const sendInTurn = useCallback(async <T,>(id: string, send: () => Promise<T>): Promise<T> => {
        const before = sending.current.get(id);
        const run = before ? before.then(send, send) : send();
        sending.current.set(id, run);
        try {
            return await run;
        } finally {
            if (sending.current.get(id) === run) sending.current.delete(id);
        }
    }, []);

    const updateArticle = useCallback(async (id: string, updates: Partial<Article>) => {
        // Quem lê logo em seguida (o próximo envio do mesmo artigo) já vê a mudança, antes da renderização.
        latest.current = latest.current.map((a) => (a.id === id ? { ...a, ...updates } : a));
        // Update local state and capture current generating status in one pass
        let wasGenerating = false;
        setArticles((prev) => {
            const current = prev.find((a) => a.id === id);
            wasGenerating = current?.generationStatus === "generating";
            return prev.map((a) => (a.id === id ? { ...a, ...updates } : a));
        });

        // Only persist to backend for meaningful updates (not intermediate phase changes)
        const persistKeys = ["htmlContent", "title", "keyword", "generationStatus", "editorialStatus",
            "seoReview", "errorMessage", "imageUrl", "wpPostId", "wpLink", "metadata"];
        const shouldPersist = Object.keys(updates).some(k => persistKeys.includes(k));

        // Don't PATCH during streaming — backend saves the final result directly.
        // Only persist when reaching a terminal state (generated/failed) or on manual edits.
        const isTerminal = updates.generationStatus === "generated" || updates.generationStatus === "failed";
        const skipPersist = wasGenerating && !isTerminal;

        if (profileId && shouldPersist && !skipPersist) {
            const onlyText = updates.htmlContent !== undefined && Object.keys(updates).length === 1;
            if (onlyText) return autosave.push(id, updates.htmlContent as string);
            if (updates.htmlContent !== undefined) autosave.drop(id);
            try {
                await updateArticleAPI(id, updates);
            } catch (error) {
                reportSaveError(error);
            }
        }
    }, [profileId, autosave]);

    const deleteArticle = useCallback(async (id: string) => {
        setArticles((prev) => prev.filter((a) => a.id !== id));
        autosave.drop(id);
        if (profileId) {
            try {
                await deleteArticleAPI(id);
            } catch (error) {
                console.error("Failed to delete article in backend:", error);
            }
        }
    }, [profileId, autosave]);

    // ─── Generation (same logic, just saves to DB now) ───────────

    const startGeneration = useCallback(
        async (
            article: Article,
            niche: string = "tecnologia",
            brandProfile?: BrandProfile | null,
            options?: { intent?: "informational" | "transactional" | "navigational"; tone?: string; secondaryKeywords?: string[]; model?: string; max_words?: number }
        ) => {
            if (abortRefs.current.has(article.id)) return;
            if (article.generationStatus === "generating" && article.asyncTaskId) return; // já está no lote
            // reserva a vaga antes de esperar pela marca, para não gerar em dobro
            const reserved = new AbortController();
            abortRefs.current.set(article.id, reserved);
            autosave.drop(article.id); // o texto digitado há pouco não pode passar por cima do novo
            setArticles((prev) => prev.map((a) => (a.id === article.id ? { ...a, generationStatus: "generating", currentPhase: "started", asyncTaskId: undefined } : a)));
            const brand = brandProfile || (await savedBrand());

            const requestPayload: ArticleRequest = {
                article_id: article.id,
                topic: article.title,
                keyword: article.keyword || "",
                niche,
                intent: options?.intent || "informational",
                tone: options?.tone,
                secondary_keywords: options?.secondaryKeywords || [],
                model: options?.model || undefined,
                max_words: options?.max_words,
                brand_profile: brand,
            };

            // SSE Streaming for real-time UI updates
            const controller = generateArticle(
                requestPayload,
                (event: SSEEvent) => {
                    const phase = event.phase || (event.data?.phase as string | undefined);
                    const updates: Partial<Article> = { currentPhase: phase };
                    if (event.data?.draft) updates.htmlContent = event.data.draft as string;
                    if (event.data?.title) updates.title = event.data.title as string;
                    if (event.event === "complete") {
                        updates.generationStatus = "generated";
                        updates.currentPhase = "done";
                        if (event.data?.seo_review) {
                            updates.seoReview = event.data.seo_review as SeoReview;
                        }
                        // a capa que a API já gerou: sem isto o editor pediria outra
                        if (event.data?.image_url) updates.imageUrl = event.data.image_url as string;
                        // fontes e pauta, para as abas do editor
                        updates.researchData = event.data?.research_data as Article["researchData"];
                        updates.keywordBrief = event.data?.keyword_brief as Article["keywordBrief"];
                        updates.articleOutline = event.data?.article_outline as Article["articleOutline"];
                        abortRefs.current.delete(article.id);
                    }
                    if (event.event === "error") {
                        updates.generationStatus = "failed";
                        updates.errorMessage = (event.data?.error as string) || "Erro desconhecido";
                        abortRefs.current.delete(article.id);
                    }
                    updateArticle(article.id, updates);
                },
                async (error: Error) => {
                    // A geração segue no servidor: um artigo novo pode já estar gravado.
                    if (error instanceof GenerationInterrupted && !hasText(article.htmlContent)) {
                        const saved = await getArticles()
                            .then((list) => list.find((a) => a.id === article.id))
                            .catch(() => undefined);
                        if (saved?.generationStatus === "generated" && saved.htmlContent) {
                            setArticles((prev) => prev.map((a) => (a.id === article.id ? saved : a)));
                            abortRefs.current.delete(article.id);
                            return;
                        }
                    }
                    updateArticle(article.id, {
                        generationStatus: "failed",
                        errorMessage: errorText(error, "A geração do artigo foi interrompida."),
                    });
                    abortRefs.current.delete(article.id);
                },
                () => { abortRefs.current.delete(article.id); }
            );
            abortRefs.current.set(article.id, controller);
        },
        [updateArticle, autosave]
    );

    const startBulk = useCallback(
        async (
            newArticles: Article[],
            niche: string = "tecnologia",
            brandProfile?: BrandProfile | null
        ) => {
            const brand = brandProfile || (await savedBrand());
            const requests: ArticleRequest[] = newArticles.map(a => ({
                article_id: a.id,
                topic: a.title,
                niche,
                intent: "informational",
                brand_profile: brand,
            }));

            const { tasks } = await startBulkGeneration(requests);
            // uma tarefa por pedido, na mesma ordem; a API já gravou o andamento no artigo
            const taskOf = new Map(tasks.map((task, i) => [newArticles[i].id, task.task_id]));
            setArticles((prev) => prev.map((a) => (taskOf.has(a.id)
                ? { ...a, generationStatus: "generating", currentPhase: "started", asyncTaskId: taskOf.get(a.id), errorMessage: undefined }
                : a)));
        },
        []
    );

    // ─── Lote: acompanha o que está gerando, também depois de recarregar ───
    const watching = useMemo(
        () => articles
            .filter((a) => a.generationStatus === "generating" && a.asyncTaskId)
            .map((a) => `${a.id}|${a.asyncTaskId}`)
            .join(","),
        [articles],
    );

    useEffect(() => {
        if (!profileId || !watching) return;
        const pairs = watching.split(",").map((pair) => pair.split("|"));
        let busy = false;

        /** A API grava o artigo sozinha; isto só cobre o caso em que o banco não gravou. */
        const fromTask = async (id: string, taskId: string) => {
            const task = await pollTaskStatus(taskId);
            if (task.status === "done" && task.result) {
                updateArticle(id, {
                    generationStatus: "generated",
                    currentPhase: "done",
                    htmlContent: task.result.draft,
                    title: task.result.title,
                    seoReview: task.result.seo_review,
                    researchData: task.result.research_data,
                    keywordBrief: task.result.keyword_brief,
                    articleOutline: task.result.article_outline,
                });
            } else if (task.status === "failed") {
                updateArticle(id, { generationStatus: "failed", errorMessage: task.error || "Erro em lote" });
            }
        };

        const check = async () => {
            if (busy) return;
            busy = true;
            try {
                const tasks = new Map((await listTasks()).map((t) => [t.task_id, t]));
                setArticles((prev) => prev.map((a) => {
                    const phase = a.asyncTaskId ? tasks.get(a.asyncTaskId)?.phase : undefined;
                    return a.generationStatus === "generating" && phase && phase !== a.currentPhase
                        ? { ...a, currentPhase: phase } : a;
                }));
                const finished = pairs.filter(([, taskId]) => {
                    const status = tasks.get(taskId)?.status;
                    return status !== "pending" && status !== "running";
                });
                if (finished.length === 0) return;
                const saved = new Map((await getArticles()).map((a) => [a.id, a]));
                for (const [id, taskId] of finished) {
                    const article = saved.get(id);
                    if (!article) continue;
                    if (article.generationStatus === "generating") await fromTask(id, taskId);
                    else setArticles((prev) => prev.map((a) => (a.id === id ? article : a)));
                }
            } catch { /* tenta de novo no próximo ciclo */ }
            finally { busy = false; }
        };

        const timer = setInterval(check, 5000);
        return () => clearInterval(timer);
    }, [profileId, watching, updateArticle]);

    const value = useMemo(() => ({
        articles: profileId ? articles : [],
        addArticle,
        updateArticle,
        deleteArticle,
        startGeneration,
        startBulk,
        getArticleById,
        sendInTurn,
        isLoading,
        loadError: loaded.error,
        reload,
    }), [profileId, articles, addArticle, updateArticle, deleteArticle, startGeneration, startBulk, getArticleById, sendInTurn, isLoading, loaded.error, reload]);

    return <ArticleContext.Provider value={value}>{children}</ArticleContext.Provider>;
}
