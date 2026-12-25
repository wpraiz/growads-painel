"use client";

/** Criar artigo: o que o gerador precisa saber, em um formulário só. */

import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Loading, Notice, PageHeader } from "@/components/states";
import { useArticles, type Article } from "@/lib/ArticleContext";
import { getBenchmarks, getBrandProfile, getModels, type ArticleRequest, type BrandProfile, type ModelOption } from "@/lib/api";
import { authFetch } from "@/lib/auth-fetch";
import { useAfterMount } from "@/lib/hooks";

const PRESETS_KEY = "wpraiz-presets";

interface Preset {
    id: string;
    name: string;
    tone: string[];
    articleSize?: string;
}

const INTENTS: { id: ArticleRequest["intent"]; label: string }[] = [
    { id: "informational", label: "Informar" },
    { id: "transactional", label: "Levar a uma ação ou compra" },
    { id: "navigational", label: "Levar a uma marca ou página" },
];

const TONES = [
    "didático e acessível",
    "formal e corporativo",
    "casual e conversacional",
    "técnico e detalhado",
];

const SIZES = [
    { words: 800, label: "Curto, perto de 800 palavras" },
    { words: 1500, label: "Médio, perto de 1.500 palavras" },
    { words: 2500, label: "Longo, perto de 2.500 palavras" },
];

const label = "mb-1 block text-sm font-medium";

function Wizard() {
    const router = useRouter();
    const params = useSearchParams();
    const { addArticle, startGeneration } = useArticles();

    const [keyword, setKeyword] = useState(params.get("keyword") || "");
    const [title, setTitle] = useState("");
    const [niche, setNiche] = useState("geral");
    const [intent, setIntent] = useState<ArticleRequest["intent"]>("informational");
    const [tone, setTone] = useState(TONES[0]);
    const [words, setWords] = useState(1500);
    const [secondary, setSecondary] = useState("");
    const [model, setModel] = useState("");
    const [folder, setFolder] = useState("");

    const [niches, setNiches] = useState<string[]>([]);
    const [models, setModels] = useState<ModelOption[]>([]);
    const [presets, setPresets] = useState<Preset[]>([]);
    const [brand, setBrand] = useState<BrandProfile | null>(null);

    const [suggesting, setSuggesting] = useState<"" | "keyword" | "title">("");
    const [suggestError, setSuggestError] = useState("");
    const [submitting, setSubmitting] = useState(false);

    useAfterMount(() => {
        // Listas de apoio: sem elas o formulário funciona com os padrões.
        getBenchmarks().then((data) => setNiches(data.niches.map((n) => n.niche_name))).catch(() => {});
        getModels().then((data) => setModels(data.models)).catch(() => {});
        getBrandProfile().then((data) => setBrand(data.is_configured ? data : null)).catch(() => {});
        try {
            const saved = JSON.parse(localStorage.getItem(PRESETS_KEY) || "[]");
            if (Array.isArray(saved)) setPresets(saved);
        } catch { /* sem predefinições neste navegador */ }
    });

    const applyPreset = (id: string) => {
        const preset = presets.find((p) => p.id === id);
        const first = preset?.tone?.[0]?.toLowerCase() ?? "";
        const match =
            first.startsWith("didát") ? TONES[0]
            : ["formal", "profissional", "analítico", "objetivo"].includes(first) ? TONES[1]
            : ["casual", "engajador", "persuasivo"].includes(first) ? TONES[2]
            : first.startsWith("técn") ? TONES[3]
            : null;
        if (match) setTone(match);
        // "1500-2000 palavras" vira o tamanho mais próximo da lista
        const numbers = (preset?.articleSize?.match(/\d+/g) ?? []).map(Number);
        if (numbers.length) {
            const target = numbers.reduce((a, b) => a + b, 0) / numbers.length;
            setWords(SIZES.reduce((best, s) => (Math.abs(s.words - target) < Math.abs(best - target) ? s.words : best), SIZES[0].words));
        }
    };

    const suggest = async (field: "keyword" | "title") => {
        setSuggesting(field);
        setSuggestError("");
        try {
            const response = await authFetch("/api/ai-suggest", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ field, context: { keyword: keyword.trim(), niche, topic: title.trim() } }),
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.suggestion) throw new Error(data.error || "A sugestão não veio. Escreva à mão ou tente de novo.");
            if (field === "keyword") setKeyword(data.suggestion);
            else setTitle(data.suggestion);
        } catch (error) {
            setSuggestError(error instanceof Error ? error.message : "A sugestão não veio.");
        } finally {
            setSuggesting("");
        }
    };

    const ready = keyword.trim().length >= 3;

    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!ready || submitting) return;
        setSubmitting(true);

        const article: Article = {
            id: crypto.randomUUID(),
            title: title.trim() || keyword.trim(),
            keyword: keyword.trim(),
            folder: folder.trim() || undefined,
            // quem marca "Gerando" é a geração: recarregar antes de ela começar não prende o artigo
            generationStatus: "idle",
            generationType: "one_shot",
            editorialStatus: "draft",
            createdBy: "Você",
            createdAt: new Date().toISOString().split("T")[0],
        };

        // o artigo precisa existir na API antes de a geração começar a gravar nele
        await addArticle(article);
        startGeneration(article, niche, brand, {
            intent,
            tone,
            secondaryKeywords: secondary.split(",").map((k) => k.trim()).filter(Boolean).slice(0, 20),
            model: model || undefined,
            max_words: words,
        });
        router.push(`/editor/${article.id}`);
    };

    const suggestButton = (field: "keyword" | "title", enabled: boolean) => (
        <button type="button" onClick={() => void suggest(field)} disabled={!enabled || suggesting !== ""} className="b2b-button-secondary disabled:opacity-50">
            {suggesting === field ? "Sugerindo" : "Sugerir"}
        </button>
    );

    return (
        <main className="h-dvh overflow-y-auto">
            <div className="mx-auto max-w-2xl p-4 md:p-8">
                <Link href="/planner" className="ga-touch mb-4 inline-flex items-center text-sm underline" style={{ color: "var(--text-muted)" }}>
                    Voltar aos artigos
                </Link>
                <PageHeader title="Criar artigo" description="Só a palavra-chave é obrigatória." />

                <form onSubmit={submit} className="space-y-5">
                    <div>
                        <label htmlFor="new-keyword" className={label}>Palavra-chave</label>
                        <div className="flex gap-2">
                            <input id="new-keyword" required minLength={3} maxLength={200} className="b2b-input min-w-0 flex-1" placeholder="Ex.: horta em apartamento" value={keyword} onChange={(e) => setKeyword(e.target.value)} />
                            {suggestButton("keyword", true)}
                        </div>
                    </div>
                    <div>
                        <label htmlFor="new-title" className={label}>Título (opcional)</label>
                        <div className="flex gap-2">
                            <input id="new-title" maxLength={200} className="b2b-input min-w-0 flex-1" value={title} onChange={(e) => setTitle(e.target.value)} />
                            {suggestButton("title", keyword.trim().length > 0)}
                        </div>
                    </div>
                    {suggestError && <Notice tone="warning" title={suggestError} />}

                    <div className="grid gap-5 sm:grid-cols-2">
                        <div>
                            <label htmlFor="new-niche" className={label}>Nicho</label>
                            <input id="new-niche" list="new-niches" maxLength={100} className="b2b-input w-full" value={niche} onChange={(e) => setNiche(e.target.value)} />
                            <datalist id="new-niches">
                                {niches.map((name) => <option key={name} value={name} />)}
                            </datalist>
                        </div>
                        <div>
                            <label htmlFor="new-intent" className={label}>Objetivo de quem busca</label>
                            <select id="new-intent" className="b2b-select w-full" style={{ width: "100%" }} value={intent} onChange={(e) => setIntent(e.target.value as ArticleRequest["intent"])}>
                                {INTENTS.map((i) => <option key={i.id} value={i.id}>{i.label}</option>)}
                            </select>
                        </div>
                        <div>
                            <label htmlFor="new-tone" className={label}>Tom</label>
                            <select id="new-tone" className="b2b-select" style={{ width: "100%" }} value={tone} onChange={(e) => setTone(e.target.value)}>
                                {TONES.map((t) => <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>)}
                            </select>
                        </div>
                        <div>
                            <label htmlFor="new-size" className={label}>Tamanho</label>
                            <select id="new-size" className="b2b-select" style={{ width: "100%" }} value={words} onChange={(e) => setWords(Number(e.target.value))}>
                                {SIZES.map((s) => <option key={s.words} value={s.words}>{s.label}</option>)}
                            </select>
                        </div>
                        {models.length > 0 && (
                            <div>
                                <label htmlFor="new-model" className={label}>Modelo</label>
                                <select id="new-model" className="b2b-select" style={{ width: "100%" }} value={model} onChange={(e) => setModel(e.target.value)}>
                                    <option value="">Padrão da API</option>
                                    {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                                </select>
                            </div>
                        )}
                        {presets.length > 0 && (
                            <div>
                                <label htmlFor="new-preset" className={label}>Predefinição</label>
                                <select id="new-preset" className="b2b-select" style={{ width: "100%" }} defaultValue="" onChange={(e) => applyPreset(e.target.value)}>
                                    <option value="">Nenhuma</option>
                                    {presets.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                                </select>
                            </div>
                        )}
                    </div>

                    <div>
                        <label htmlFor="new-secondary" className={label}>Palavras secundárias (opcional, separadas por vírgula)</label>
                        <input id="new-secondary" className="b2b-input w-full" value={secondary} onChange={(e) => setSecondary(e.target.value)} />
                    </div>
                    <div>
                        <label htmlFor="new-folder" className={label}>Pasta (opcional)</label>
                        <input id="new-folder" maxLength={100} className="b2b-input w-full" value={folder} onChange={(e) => setFolder(e.target.value)} />
                    </div>

                    <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                        {brand?.brand_name ? `Será escrito com a voz da marca ${brand.brand_name}. ` : "Sem marca salva, o texto sai no tom escolhido acima. "}
                        <Link href="/knowledge" className="underline" style={{ color: "var(--brand-primary)" }}>
                            {brand ? "Rever a marca" : "Definir a marca"}
                        </Link>
                    </p>

                    <button type="submit" disabled={!ready || submitting} className="b2b-button-primary w-full sm:w-auto disabled:opacity-60">
                        {submitting ? "Começando" : "Gerar artigo"}
                    </button>
                </form>
            </div>
        </main>
    );
}

export default function NewArticlePage() {
    return (
        <Suspense fallback={<Loading />}>
            <Wizard />
        </Suspense>
    );
}
