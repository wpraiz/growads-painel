/**
 * Cliente da API do painel (apps/agents).
 *
 * Os caminhos são relativos e passam pelo repasse do Next (next.config.ts).
 * Com NEXT_PUBLIC_API_URL preenchida, o navegador chama a API direto.
 */

import { authFetch } from "@/lib/auth-fetch";
import { toApiError } from "@/lib/api-error";

// ─── Types ──────────────────────────────────────────────────────

export interface SeoReview {
    score: number;
    fidelity: number;
    seo_adherence: number;
    tone_match: number;
    readability: number;
    originality: number;
    quality: number;
    feedback: string;
    approved: boolean;
}

export interface ArticleRequest {
    /** artigo que a geração atualiza; sem ele a API usa o rascunho de mesmo título */
    article_id?: string;
    topic: string;
    keyword?: string;
    intent: "informational" | "transactional" | "navigational";
    niche?: string;
    tone?: string;
    secondary_keywords?: string[];
    model?: string;
    max_words?: number;
    brand_profile?: BrandProfile | null;
}

export interface SSEEvent {
    event: "phase_update" | "complete" | "error";
    phase: string;
    data: Record<string, unknown>;
    timestamp: string;
}

// ─── Geração com acompanhamento (SSE) ──────────────────────────

/** A API manda um batimento a cada 10 s; silêncio maior que isto é conexão parada. */
const SILENCE_MS = 45_000;

/** A conexão acabou sem `complete` nem `error`: a geração pode seguir no servidor. */
export class GenerationInterrupted extends Error {
    constructor() {
        super("A conexão caiu antes do fim da geração. Se o servidor terminar, o texto aparece ao recarregar a página.");
        this.name = "GenerationInterrupted";
    }
}

/** Gera um artigo acompanhando as etapas. Devolve o controle para cancelar. */
export function generateArticle(
    request: ArticleRequest,
    onEvent: (event: SSEEvent) => void,
    onError?: (error: Error) => void,
    onComplete?: () => void
): AbortController {
    const controller = new AbortController();

    (async () => {
        let silent = false;
        let streaming = false;
        let timer: ReturnType<typeof setTimeout> | undefined;
        const watch = () => {
            clearTimeout(timer);
            timer = setTimeout(() => {
                silent = true;
                controller.abort();
            }, SILENCE_MS);
        };

        try {
            watch();
            const res = await authFetch("/api/v1/articles/generate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(request),
                signal: controller.signal,
            });

            if (!res.ok) throw await toApiError(res, "Não foi possível começar a geração.");

            const reader = res.body?.getReader();
            if (!reader) throw new GenerationInterrupted();
            streaming = true;

            const decoder = new TextDecoder();
            let buffer = "";

            try {
                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    watch();

                    buffer += decoder.decode(value, { stream: true });

                    // Split on double newline (SSE event boundary)
                    const events = buffer.split("\n\n");
                    buffer = events.pop() || "";

                    for (const rawEvent of events) {
                        if (!rawEvent.trim()) continue;

                        const lines = rawEvent.trim().split("\n");
                        let eventType = "";
                        let dataStr = "";

                        for (const line of lines) {
                            if (line.startsWith("event: ")) {
                                eventType = line.slice(7).trim();
                            } else if (line.startsWith("data: ")) {
                                dataStr = line.slice(6).trim();
                            }
                        }

                        if (eventType && dataStr) {
                            try {
                                const parsed: SSEEvent = JSON.parse(dataStr);
                                onEvent(parsed);

                                // Close stream on terminal events
                                if (
                                    parsed.event === "complete" ||
                                    parsed.event === "error"
                                ) {
                                    reader.cancel();
                                    controller.abort();
                                    onComplete?.();
                                    return;
                                }
                            } catch {
                                // Malformed SSE data — skip
                            }
                        }
                    }
                }
            } finally {
                reader.releaseLock();
            }

            throw new GenerationInterrupted();
        } catch (err) {
            if (!silent && err instanceof DOMException && err.name === "AbortError") {
                return;
            }
            const error =
                silent || streaming ? new GenerationInterrupted()
                : err instanceof Error ? err
                : new Error(String(err));
            onError?.(error);
        } finally {
            clearTimeout(timer);
        }
    })();

    return controller;
}

// ─── Types for WordPress Publishing ─────────────────────────

export interface BrandProfile {
    brand_name: string;
    tone_of_voice: string;
    target_audience: string;
    competitors: string[];
    guidelines: string;
}

export interface PublishResponse {
    post_id: number;
    edit_link: string;
    status: string;
    link: string;
    image_url?: string;
    /** capa que este envio pôs no post; vazio se nenhuma. Se a aba não sabia do post, a que ele já tinha recebido do painel */
    wp_image_url?: string;
    /** o envio atualizou um post que já existia, em vez de criar um */
    updated?: boolean;
    /** por onde publicou: plugin WPRaiz ou API padrão do WordPress */
    via?: string;
    /** avisos que a pessoa precisa ver (ex.: publicado sem capa) */
    warnings?: string[];
    /** site onde o post está */
    site_url?: string;
}

export interface SimplePublishRequest {
    title: string;
    content: string;
    slug?: string;
    status?: "draft" | "publish" | "future";
    scheduled_date?: string; // ISO 8601 para status "future"
    generate_image?: boolean;
    seo_title?: string;
    seo_desc?: string;
    /** post já criado, para atualizar em vez de criar outro */
    wp_post_id?: number;
    /** site onde o `wp_post_id` foi criado */
    wp_site?: string;
    /** como o post ficou no último envio; `publish` = o painel entende que está no ar */
    wp_status?: string;
    /** capa que o editor mostra: é ela que vai ao WordPress */
    image_url?: string;
    /** capa já mandada a este post (vazio = nenhuma; ausente = não se sabe) */
    wp_image_url?: string;
    /** artigo de onde o envio sai: a API confere o post que ele já tem e passa um envio de cada vez */
    article_id?: string;
}

async function getJson<T>(path: string, fallback: string): Promise<T> {
    const res = await authFetch(path);
    if (!res.ok) throw await toApiError(res, fallback);
    return res.json();
}

async function sendJson<T>(path: string, body: unknown, fallback: string, method = "POST", init?: RequestInit): Promise<T> {
    const res = await authFetch(path, {
        ...init,
        method,
        headers: { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) throw await toApiError(res, fallback);
    return res.json();
}

/** Publica no site conectado. As credenciais ficam na API. */
export function publishToWordPress(request: SimplePublishRequest): Promise<PublishResponse> {
    return sendJson("/api/v1/publish", request, "Não foi possível publicar.");
}

export function generateFeaturedImage(title: string): Promise<{ image_url: string }> {
    return sendJson("/api/v1/publish/image", { title }, "Não foi possível gerar a imagem.");
}

// ─── Marca e site WordPress ─────────────────────────────────

export function getBrandProfile(): Promise<BrandProfile & { is_configured: boolean }> {
    return getJson("/api/v1/settings/brand", "Não foi possível ler a marca.");
}

export function saveBrandProfile(profile: BrandProfile): Promise<{ status: string }> {
    return sendJson("/api/v1/settings/brand", profile, "Não foi possível salvar a marca.");
}

export interface WPCredentialsResponse {
    wp_url: string;
    wp_user: string;
    wp_app_password: string;
    is_configured: boolean;
    is_connected: boolean;
}

export interface WPCredentialsInput {
    wp_url: string;
    wp_user: string;
    wp_app_password: string;
}

export interface WPTestResult {
    plugin_active?: boolean;
    plugin_version?: string | null;
    plugin_url?: string;
    seo_plugin?: string | null;
}

export function getWPCredentials(): Promise<WPCredentialsResponse> {
    return getJson("/api/v1/settings/wp-credentials", "Não foi possível ler o site conectado.");
}

export function saveWPCredentials(creds: WPCredentialsInput): Promise<{ status: string }> {
    return sendJson("/api/v1/settings/wp-credentials", creds, "Não foi possível salvar o site.");
}

/** Testa o que foi digitado, sem guardar. */
export function testWPInput(creds: WPCredentialsInput): Promise<WPTestResult> {
    return sendJson("/api/v1/wordpress/test", creds, "Não foi possível testar o site.");
}

/** Testa o site guardado; a senha não sai da API. */
export async function testWPConnection(): Promise<WPTestResult> {
    const data = await sendJson<WPTestResult & { is_configured: boolean; is_connected: boolean; error?: string | null }>(
        "/api/v1/settings/wp-credentials/test",
        undefined,
        "Não foi possível testar o site.",
    );
    if (!data.is_configured) throw new Error("Nenhum site guardado para testar.");
    if (!data.is_connected) throw new Error(data.error || "O WordPress não aceitou a conexão.");
    return data;
}

export interface ModelOption {
    id: string;
    name: string;
    description: string;
    default: boolean;
}

export function getModels(): Promise<{ models: ModelOption[]; default: string }> {
    return getJson("/api/v1/models", "Não foi possível ler os modelos.");
}

// ─── Reference / Benchmarks API ─────────────────────────────

export interface NicheBenchmark {
    niche_name: string;
    target_word_count_min: number;
    target_word_count_max: number;
    target_h2_min: number;
    target_h2_max: number;
    avg_word_count: number;
    median_word_count: number;
    avg_h2: number;
    avg_h3: number;
    structure_style: string;
    top_domains: string[];
}

export function getBenchmarks(): Promise<{ total: number; niches: NicheBenchmark[] }> {
    return getJson("/api/v1/reference/benchmarks", "Não foi possível ler os nichos.");
}


// ─── Async Generation (Background — survives page close) ─────

export interface TaskStatusResponse {
    task_id: string;
    status: "pending" | "running" | "done" | "failed";
    topic: string;
    progress: Array<{
        node?: string;
        phase?: string;
        message?: string;
        word_count?: number;
        score?: number;
    }>;
    created_at: number;
    updated_at: number;
    result?: {
        title: string;
        draft: string;
        word_count: number;
        score: number;
        seo_review?: SeoReview;
        approved: boolean;
        research_data?: Article["researchData"];
        keyword_brief?: Article["keywordBrief"];
        article_outline?: Article["articleOutline"];
    };
    error?: string;
}

export function startAsyncGeneration(request: ArticleRequest): Promise<{ task_id: string; status: string }> {
    return sendJson("/api/v1/articles/generate/async", request, "Não foi possível começar a geração.");
}

export function pollTaskStatus(taskId: string): Promise<TaskStatusResponse> {
    return getJson(`/api/v1/articles/tasks/${taskId}`, "Não foi possível acompanhar a geração.");
}

/** As gerações que a API ainda conhece, sem o texto: uma consulta serve para o lote inteiro. */
export function listTasks(): Promise<{ task_id: string; status: TaskStatusResponse["status"]; phase?: string | null }[]> {
    return getJson("/api/v1/articles/tasks?limit=100", "Não foi possível acompanhar a geração.");
}

export function startBulkGeneration(
    requests: ArticleRequest[],
): Promise<{ count: number; tasks: { topic: string; task_id: string }[] }> {
    return sendJson("/api/v1/articles/generate/bulk", requests, "Não foi possível começar o lote.");
}

// ─── Site Knowledge ─────────────────────────────────────────────

export interface SiteArticle {
    url: string;
    title: string;
    categories: string[];
}

export interface SiteCategory {
    id: number;
    name: string;
    slug: string;
    count: number;
}

export interface SiteKnowledgeResponse {
    site_url: string;
    articles: SiteArticle[];
    categories: SiteCategory[];
    total_articles: number;
    total_categories: number;
}

export function getSiteKnowledge(): Promise<SiteKnowledgeResponse> {
    return getJson("/api/v1/site/knowledge", "Não foi possível ler o site.");
}

// ─── Articles API ───────────────────────────────────────────────

export type GenerationStatus = "idle" | "generating" | "generated" | "failed";
export type GenerationType = "one_shot" | "two_steps" | "refresh" | "linking" | "manual";
export type EditorialStatus = "draft" | "review" | "published";

export interface ArticleOutline {
    title_suggestion?: string;
    meta_description?: string;
    sections?: Array<{ type?: string; heading: string | null; summary?: string }>;
    [key: string]: unknown;
}

export interface Article {
    id: string;
    title: string;
    keyword: string;
    generationStatus: GenerationStatus;
    generationType: GenerationType;
    editorialStatus: EditorialStatus;
    folder?: string;
    createdBy: string;
    createdAt: string;
    htmlContent?: string;
    metadata?: Record<string, unknown>;
    seoReview?: SeoReview;
    currentPhase?: string;
    errorMessage?: string;
    imageUrl?: string;
    wpPostId?: number;
    wpLink?: string;
    asyncTaskId?: string;
    researchData?: { sources?: Array<{ url?: string; title?: string; snippet?: string; word_count?: number }>; trends?: string[] } | null;
    keywordBrief?: Record<string, unknown> | null;
    articleOutline?: ArticleOutline | null;
    updatedAt?: string;
}

// ─── camelCase↔snake_case field mapping ─────────────────────────

const camelToSnakeMap: Record<string, string> = {
    htmlContent: "html_content",
    generationStatus: "generation_status",
    generationType: "generation_type",
    editorialStatus: "editorial_status",
    currentPhase: "current_phase",
    errorMessage: "error_message",
    imageUrl: "image_url",
    wpPostId: "wp_post_id",
    wpLink: "wp_link",
    asyncTaskId: "async_task_id",
    seoReview: "seo_review",
    researchData: "research_data",
    keywordBrief: "keyword_brief",
    articleOutline: "article_outline",
    createdBy: "created_by",
    createdAt: "created_at",
    updatedAt: "updated_at",
};

function toSnakeCase(data: Partial<Article>): Record<string, unknown> {
    const snakeData: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(data)) {
        if (value === undefined) continue;
        snakeData[camelToSnakeMap[key] || key] = value;
    }
    return snakeData;
}

function mapArticleFromApi(data: Record<string, unknown>): Article {
    return {
        id: (data.id as string) || "",
        title: (data.title as string) || "",
        keyword: (data.keyword as string) || "",
        htmlContent: (data.html_content as string) || (data.htmlContent as string) || "",
        generationStatus: ((data.generation_status || data.generationStatus) as GenerationStatus) || "idle",
        generationType: ((data.generation_type || data.generationType) as GenerationType) || "one_shot",
        editorialStatus: ((data.editorial_status || data.editorialStatus) as EditorialStatus) || "draft",
        folder: (data.folder as string) || undefined,
        metadata: (data.metadata as Record<string, unknown>) || undefined,
        seoReview: (data.seo_review || data.seoReview) as SeoReview | undefined,
        currentPhase: (data.current_phase as string) || (data.currentPhase as string) || undefined,
        errorMessage: (data.error_message as string) || (data.errorMessage as string) || undefined,
        imageUrl: (data.image_url as string) || (data.imageUrl as string) || undefined,
        wpPostId: (data.wp_post_id as number) || (data.wpPostId as number) || undefined,
        wpLink: (data.wp_link as string) || (data.wpLink as string) || undefined,
        asyncTaskId: (data.async_task_id as string) || (data.asyncTaskId as string) || undefined,
        researchData: (data.research_data || data.researchData || undefined) as Article["researchData"],
        keywordBrief: (data.keyword_brief || data.keywordBrief || undefined) as Record<string, unknown> | undefined,
        articleOutline: (data.article_outline || data.articleOutline || undefined) as ArticleOutline | undefined,
        createdBy: (data.created_by as string) || (data.createdBy as string) || "",
        createdAt: (data.created_at as string) || (data.createdAt as string) || "",
        updatedAt: (data.updated_at as string) || (data.updatedAt as string) || "",
    };
}

export async function getArticles(): Promise<Article[]> {
    const data = await getJson<unknown>("/api/v1/articles", "Não foi possível ler os artigos.");
    return (Array.isArray(data) ? data : []).map(mapArticleFromApi);
}

export async function createArticle(data: Partial<Article>): Promise<Article> {
    return mapArticleFromApi(await sendJson("/api/v1/articles", toSnakeCase(data), "Não foi possível criar o artigo."));
}

export async function updateArticleAPI(id: string, data: Partial<Article>, init?: RequestInit): Promise<Article> {
    return mapArticleFromApi(
        await sendJson(`/api/v1/articles/${id}`, toSnakeCase(data), "Não foi possível salvar o artigo.", "PATCH", init),
    );
}

export async function deleteArticleAPI(id: string): Promise<void> {
    const res = await authFetch(`/api/v1/articles/${id}`, { method: "DELETE" });
    if (!res.ok) throw await toApiError(res, "Não foi possível apagar o artigo.");
}
