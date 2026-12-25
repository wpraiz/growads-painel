"use client";

import { useState, useEffect, useCallback } from "react";
import {
    SlidersHorizontal,
    Plus,
    Pencil,
    Trash2,
    Check,
    Copy,
    X,
    Search,
    Star,
    StarOff,
} from "lucide-react";
import { useAuth } from "@/lib/AuthContext";
import { getSupabase, supabaseConfigured } from "@/lib/supabase";

/* ─── Types ─── */
interface Preset {
    id: string;
    name: string;
    isDefault: boolean;
    tone: string[];
    articleSize: string;
    pointOfView: string;
    structure: string[];
    language: string;
    targetKeywords: number;
}

const STORAGE_KEY = "wpraiz-presets";

const INITIAL_PRESETS: Preset[] = [
    {
        id: "1", name: "Blog Informacional", isDefault: true,
        tone: ["Profissional", "Didático"],
        articleSize: "1500-2000 palavras",
        pointOfView: "Primeira pessoa",
        structure: ["Introdução", "Pontos-chave", "Passo-a-passo", "Conclusão", "Perguntas frequentes"],
        language: "pt-BR", targetKeywords: 5,
    },
    {
        id: "2", name: "Artigo Comparativo",
        isDefault: false,
        tone: ["Analítico", "Objetivo"],
        articleSize: "2000-3000 palavras",
        pointOfView: "Terceira pessoa",
        structure: ["Introdução", "Comparativo", "Benefícios", "Conclusão"],
        language: "pt-BR", targetKeywords: 8,
    },
    {
        id: "3", name: "Tutorial Técnico",
        isDefault: false,
        tone: ["Técnico", "Didático"],
        articleSize: "2000-3000 palavras",
        pointOfView: "Segunda pessoa",
        structure: ["Introdução", "Pré-requisitos", "Passo-a-passo", "Solução de problemas", "Conclusão"],
        language: "pt-BR", targetKeywords: 6,
    },
    {
        id: "4", name: "Lista Casual",
        isDefault: false,
        tone: ["Casual", "Engajador"],
        articleSize: "1000-1500 palavras",
        pointOfView: "Segunda pessoa",
        structure: ["Introdução", "Pontos-chave", "Chamada para ação"],
        language: "pt-BR", targetKeywords: 4,
    },
];

const TONE_OPTIONS = ["Profissional", "Didático", "Casual", "Formal", "Técnico", "Engajador", "Analítico", "Objetivo", "Persuasivo"];
const SIZE_OPTIONS = ["500-1000 palavras", "1000-1500 palavras", "1500-2000 palavras", "2000-3000 palavras", "3000+ palavras"];
const POV_OPTIONS = ["Primeira pessoa", "Segunda pessoa", "Terceira pessoa", "Impessoal"];
const STRUCTURE_OPTIONS = ["Introdução", "Pontos-chave", "Benefícios", "Comparativo", "Pré-requisitos", "Passo-a-passo", "Solução de problemas", "Chamada para ação", "Conclusão", "Perguntas frequentes"];

/* ─── DB helpers ─── */
function dbToPreset(row: Record<string, unknown>): Preset {
    return {
        id: row.id as string,
        name: (row.name as string) || "",
        isDefault: (row.is_default as boolean) || false,
        tone: (row.tone as string[]) || ["Profissional"],
        articleSize: (row.article_size as string) || "1500-2000 palavras",
        pointOfView: (row.point_of_view as string) || "Primeira pessoa",
        structure: (row.structure as string[]) || ["Introdução", "Conclusão"],
        language: (row.language as string) || "pt-BR",
        targetKeywords: (row.target_keywords as number) || 5,
    };
}

function presetToDb(p: Preset, userId: string) {
    return {
        id: p.id.startsWith("p-") ? undefined : p.id, // let DB assign uuid for new
        user_id: userId,
        name: p.name,
        is_default: p.isDefault,
        tone: p.tone,
        article_size: p.articleSize,
        point_of_view: p.pointOfView,
        structure: p.structure,
        language: p.language,
        target_keywords: p.targetKeywords,
    };
}

export default function PresetsPage() {
    const [presets, setPresets] = useState<Preset[]>([]);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [showCreate, setShowCreate] = useState(false);
    const [createName, setCreateName] = useState("");
    const [searchFilter, setSearchFilter] = useState("");
    const [filterTone, setFilterTone] = useState<string>("all");
    const { user } = useAuth();
    const profileId = user?.id;

    // Load from Supabase (or localStorage fallback)
    useEffect(() => {
        // Helper: load from localStorage
        const loadFromLocalStorage = () => {
            try {
                const saved = localStorage.getItem(STORAGE_KEY);
                if (saved) { setTimeout(() => setPresets(JSON.parse(saved)), 0); return true; }
            } catch { /* ignore */ }
            return false;
        };

        if (!profileId || !supabaseConfigured) {
            if (!loadFromLocalStorage()) {
                setTimeout(() => setPresets(INITIAL_PRESETS), 0);
            }
            return;
        }
        // Try Supabase first (may fail if profileId is Firebase UID, not UUID)
        getSupabase()
            .then(async (supabase) => {
                const { data, error } = await supabase.from("presets").select("*").eq("user_id", profileId).order("created_at");
                if (error) {
                    console.debug("[presets] Supabase query failed (Firebase UID not UUID):", error.code);
                    // Fallback to localStorage
                    if (!loadFromLocalStorage()) {
                        setPresets(INITIAL_PRESETS);
                        localStorage.setItem(STORAGE_KEY, JSON.stringify(INITIAL_PRESETS));
                    }
                    return;
                }
                if (data && data.length > 0) {
                    setPresets(data.map(dbToPreset));
                } else {
                    // Seed initial presets
                    try {
                        const seeds = INITIAL_PRESETS.map(p => ({
                            user_id: profileId,
                            name: p.name,
                            is_default: p.isDefault,
                            tone: p.tone,
                            article_size: p.articleSize,
                            point_of_view: p.pointOfView,
                            structure: p.structure,
                            language: p.language,
                            target_keywords: p.targetKeywords,
                        }));
                        const { data: inserted } = await supabase.from("presets").insert(seeds).select();
                        if (inserted) setPresets(inserted.map(dbToPreset));
                        else setPresets(INITIAL_PRESETS);
                    } catch {
                        console.debug("[presets] Supabase insert failed, using localStorage");
                        setPresets(INITIAL_PRESETS);
                        localStorage.setItem(STORAGE_KEY, JSON.stringify(INITIAL_PRESETS));
                    }
                }
            })
            .catch(() => {
                console.debug("[presets] Supabase unreachable, using localStorage");
                if (!loadFromLocalStorage()) {
                    setPresets(INITIAL_PRESETS);
                    localStorage.setItem(STORAGE_KEY, JSON.stringify(INITIAL_PRESETS));
                }
            });
    }, [profileId]);

    const save = useCallback((items: Preset[]) => {
        setPresets(items);
        if (!profileId) {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
            return;
        }
        // Async sync to Supabase — we don't await, optimistic updates
        // This is a simple approach: upsert all changed items
        localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
    }, [profileId]);

    // Persist individual changes to Supabase (with silent fallback)
    const saveToDb = useCallback(async (preset: Preset) => {
        if (!profileId || !supabaseConfigured) return;
        try {
            const supabase = await getSupabase();
            const row = presetToDb(preset, profileId);
            if (preset.id.startsWith("p-")) {
                // New preset — insert and get real ID
                const { data, error } = await supabase.from("presets").insert(row).select().single();
                if (error) {
                    console.debug("[presets] Supabase insert failed:", error.code);
                    return;
                }
                if (data) {
                    setPresets(prev => prev.map(p => p.id === preset.id ? dbToPreset(data) : p));
                }
            } else {
                const { error } = await supabase.from("presets").update(row).eq("id", preset.id);
                if (error) console.debug("[presets] Supabase update failed:", error.code);
            }
        } catch {
            console.debug("[presets] Supabase operation failed silently");
        }
    }, [profileId]);

    const handleDelete = (id: string) => {
        save(presets.filter((p) => p.id !== id));
        if (profileId && supabaseConfigured && !id.startsWith("p-")) {
            getSupabase().then(async (supabase) => { await supabase.from("presets").delete().eq("id", id); }).catch(() => {
                console.debug("[presets] Supabase delete failed silently");
            });
        }
    };

    const handleDuplicate = (preset: Preset) => {
        const dup = { ...preset, id: `p-${Date.now()}`, name: `${preset.name} (cópia)`, isDefault: false };
        save([...presets, dup]);
        saveToDb(dup);
    };

    const handleSetDefault = (id: string) => {
        const updated = presets.map((p) => ({ ...p, isDefault: p.id === id }));
        save(updated);
        if (profileId && supabaseConfigured) {
            // Reset all defaults, set the new one (silently ignore if Supabase rejects Firebase UID)
            getSupabase().then(async (supabase) => {
                const { error } = await supabase.from("presets").update({ is_default: false }).eq("user_id", profileId);
                if (error) { console.debug("[presets] Supabase setDefault skipped:", error.code); return; }
                if (!id.startsWith("p-")) await supabase.from("presets").update({ is_default: true }).eq("id", id);
            }).catch(() => { /* silent */ });
        }
    };

    const handleCreate = () => {
        if (!createName.trim()) return;
        const newPreset: Preset = {
            id: `p-${Date.now()}`,
            name: createName.trim(),
            isDefault: false,
            tone: ["Profissional"],
            articleSize: "1500-2000 palavras",
            pointOfView: "Primeira pessoa",
            structure: ["Introdução", "Conclusão"],
            language: "pt-BR",
            targetKeywords: 5,
        };
        save([...presets, newPreset]);
        saveToDb(newPreset);
        setCreateName("");
        setShowCreate(false);
        setEditingId(newPreset.id);
    };

    const toggleStructure = (presetId: string, item: string) => {
        const updated = presets.map((p) => p.id !== presetId ? p : {
            ...p, structure: p.structure.includes(item) ? p.structure.filter((s) => s !== item) : [...p.structure, item],
        });
        save(updated);
        const changed = updated.find(p => p.id === presetId);
        if (changed) saveToDb(changed);
    };

    const toggleTone = (presetId: string, tone: string) => {
        const updated = presets.map((p) => p.id !== presetId ? p : {
            ...p, tone: p.tone.includes(tone) ? p.tone.filter((t) => t !== tone) : [...p.tone, tone],
        });
        save(updated);
        const changed = updated.find(p => p.id === presetId);
        if (changed) saveToDb(changed);
    };

    // Filters
    const allTones = [...new Set(presets.flatMap((p) => p.tone))];
    const filtered = presets.filter((p) => {
        if (searchFilter && !p.name.toLowerCase().includes(searchFilter.toLowerCase())) return false;
        if (filterTone !== "all" && !p.tone.includes(filterTone)) return false;
        return true;
    });

    return (
        <div className="flex flex-col h-full" style={{ background: "var(--bg-deep)" }}>
            {/* Header */}
            <div className="px-4 md:px-8 py-5 border-b" style={{ borderColor: "var(--border-default)" }}>
                <div className="flex items-start justify-between gap-3 mb-4">
                    <div>
                        <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Predefinições</h1>
                        <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                            Ao criar um artigo, a predefinição escolhida ajusta o tom e o tamanho. Ponto de vista e estrutura ficam como sua referência.
                        </p>
                    </div>
                    <button onClick={() => setShowCreate(true)} className="b2b-button-primary px-3 py-1.5 text-xs flex items-center gap-1.5">
                        <Plus className="w-3.5 h-3.5" />
                        Nova
                    </button>
                </div>

                {/* Search + Filter bar */}
                <div className="flex flex-wrap items-center gap-2">
                    <div className="b2b-search-wrapper flex-1 min-w-48">
                        <Search className="w-4 h-4" />
                        <input
                            type="text" value={searchFilter} onChange={(e) => setSearchFilter(e.target.value)}
                            aria-label="Buscar predefinição"
                            placeholder="Buscar predefinição"
                        />
                        {searchFilter && <button onClick={() => setSearchFilter("")} aria-label="Limpar busca"><X className="w-3.5 h-3.5" style={{ color: "var(--text-muted)" }} /></button>}
                    </div>
                    <select
                        aria-label="Filtrar por tom" value={filterTone} onChange={(e) => setFilterTone(e.target.value)}
                        className="b2b-select">
                        <option value="all">Todos os tons</option>
                        {allTones.map((t) => <option key={t} value={t}>{t}</option>)}
                    </select>
                    <span className="text-xs whitespace-nowrap" style={{ color: "var(--text-muted)" }}>
                        {filtered.length} de {presets.length}
                    </span>
                </div>
            </div>

            {/* Create Form */}
            {showCreate && (
                <div className="mx-4 md:mx-8 mt-3 p-3 rounded-lg" style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}>
                    <div className="flex gap-2">
                        <input type="text" value={createName} onChange={(e) => setCreateName(e.target.value)}
                            placeholder="Nome (ex: Blog Post Casual)"
                            aria-label="Nome da predefinição"
                            className="min-w-0 flex-1 px-3 py-1.5 rounded-md text-xs bg-transparent"
                            style={{ border: "1px solid var(--border-default)", color: "var(--text-primary)" }}
                            onKeyDown={(e) => e.key === "Enter" && handleCreate()}
                            autoFocus />
                        <button onClick={handleCreate} className="b2b-button-primary px-3 py-1.5 text-xs">Criar</button>
                        <button onClick={() => setShowCreate(false)} aria-label="Cancelar" className="p-1.5 flex items-center justify-center" style={{ color: "var(--text-muted)" }}><X className="w-3.5 h-3.5" /></button>
                    </div>
                </div>
            )}

            {/* Presets Grid */}
            <div className="flex-1 overflow-y-auto px-4 md:px-8 py-4">
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                    {filtered.map((preset) => {
                        const isEditing = editingId === preset.id;
                        return (
                            <div key={preset.id} className="rounded-xl overflow-hidden transition-shadow hover:shadow-md"
                                style={{ border: `1px solid ${preset.isDefault ? "var(--brand-primary)" : "var(--border-default)"}` }}>
                                {/* Card Header */}
                                <div className="flex items-center justify-between px-4 py-2.5" style={{ background: "var(--bg-surface)" }}>
                                    <div className="flex items-center gap-2 min-w-0">
                                        <SlidersHorizontal className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--brand-primary)" }} />
                                        <span className="text-xs font-semibold truncate" style={{ color: "var(--text-primary)" }}>{preset.name}</span>
                                        {preset.isDefault && (
                                            <span className="text-xs font-bold px-1.5 py-0.5 rounded-full shrink-0"
                                                style={{ background: "var(--brand-primary-light)", color: "var(--brand-primary)" }}>Padrão</span>
                                        )}
                                    </div>
                                    <div className="flex items-center gap-0.5 shrink-0">
                                        <button onClick={() => handleSetDefault(preset.id)} className="flex h-10 w-10 md:h-8 md:w-8 items-center justify-center rounded transition-colors"
                                            title={preset.isDefault ? "Padrão atual" : "Definir como padrão"}
                                            aria-label={preset.isDefault ? "Padrão atual" : "Definir como padrão"}>
                                            {preset.isDefault
                                                ? <Star className="w-3 h-3" fill="var(--warning)" style={{ color: "var(--warning)" }} />
                                                : <StarOff className="w-3 h-3" style={{ color: "var(--text-muted)" }} />}
                                        </button>
                                        <button onClick={() => setEditingId(isEditing ? null : preset.id)}
                                            className="flex h-10 w-10 md:h-8 md:w-8 items-center justify-center rounded transition-colors" style={{ color: isEditing ? "var(--brand-primary)" : "var(--text-muted)" }} aria-label="Editar predefinição">
                                            <Pencil className="w-3 h-3" />
                                        </button>
                                        <button onClick={() => handleDuplicate(preset)}
                                            className="flex h-10 w-10 md:h-8 md:w-8 items-center justify-center rounded transition-colors" style={{ color: "var(--text-muted)" }} aria-label="Duplicar predefinição">
                                            <Copy className="w-3 h-3" />
                                        </button>
                                        {!preset.isDefault && (
                                            <button onClick={() => { if (window.confirm(`Excluir a predefinição "${preset.name}"?`)) handleDelete(preset.id); }}
                                                className="flex h-10 w-10 md:h-8 md:w-8 items-center justify-center rounded transition-colors" style={{ color: "var(--text-muted)" }} aria-label="Excluir predefinição">
                                                <Trash2 className="w-3 h-3" />
                                            </button>
                                        )}
                                    </div>
                                </div>

                                {/* Card Body */}
                                <div className="px-4 py-3" style={{ background: "var(--bg-elevated)" }}>
                                    {!isEditing ? (
                                        <div className="space-y-2">
                                            {/* Row 1: Tone tags */}
                                            <div>
                                                <span className="text-xs font-semibold block mb-1" style={{ color: "var(--text-muted)" }}>Tom</span>
                                                <div className="flex flex-wrap gap-1">
                                                    {preset.tone.map((t) => (
                                                        <span key={t} className="text-xs px-2 py-0.5 rounded-full"
                                                            style={{ background: "var(--bg-surface)", color: "var(--text-secondary)", border: "1px solid var(--border-default)" }}>{t}</span>
                                                    ))}
                                                </div>
                                            </div>
                                            {/* Row 2: Quick stats */}
                                            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                                                <span style={{ color: "var(--text-muted)" }}>
                                                    Tamanho: <strong style={{ color: "var(--text-secondary)" }}>{preset.articleSize.replace(" palavras", "")}</strong>
                                                </span>
                                                <span style={{ color: "var(--text-muted)" }}>
                                                    Ponto de vista: <strong style={{ color: "var(--text-secondary)" }}>{preset.pointOfView}</strong>
                                                </span>
                                                <span style={{ color: "var(--text-muted)" }}>
                                                    Palavras-chave: <strong style={{ color: "var(--text-secondary)" }}>{preset.targetKeywords}</strong>
                                                </span>
                                            </div>
                                            {/* Row 3: Structure chips */}
                                            <div>
                                                <span className="text-xs font-semibold block mb-1" style={{ color: "var(--text-muted)" }}>Estrutura</span>
                                                <div className="flex flex-wrap gap-1">
                                                    {preset.structure.map((s, i) => (
                                                        <span key={s} className="text-xs px-1.5 py-0.5 rounded"
                                                            style={{ background: "var(--bg-surface)", color: "var(--text-muted)" }}>
                                                            {i + 1}. {s}
                                                        </span>
                                                    ))}
                                                </div>
                                            </div>
                                        </div>
                                    ) : (
                                        /* Edit Mode */
                                        <div className="space-y-3">
                                            <div>
                                                <label className="text-xs font-semibold block mb-1.5" style={{ color: "var(--text-muted)" }}>Tom de voz</label>
                                                <div className="flex flex-wrap gap-1">
                                                    {TONE_OPTIONS.map((t) => (
                                                        <button key={t} onClick={() => toggleTone(preset.id, t)}
                                                            className="text-xs px-2 py-0.5 rounded-md transition-all"
                                                            style={{
                                                                background: preset.tone.includes(t) ? "var(--brand-primary-light)" : "var(--bg-surface)",
                                                                color: preset.tone.includes(t) ? "var(--brand-primary)" : "var(--text-muted)",
                                                                border: `1px solid ${preset.tone.includes(t) ? "var(--brand-primary)" : "var(--border-default)"}`,
                                                            }}>{t}</button>
                                                    ))}
                                                </div>
                                            </div>
                                            <div className="grid grid-cols-2 gap-3">
                                                <div>
                                                    <label className="text-xs font-semibold block mb-1" style={{ color: "var(--text-muted)" }}>Tamanho</label>
                                                    <select value={preset.articleSize}
                                                        onChange={(e) => save(presets.map((pr) => pr.id === preset.id ? { ...pr, articleSize: e.target.value } : pr))}
                                                        className="w-full px-2 py-1.5 text-xs rounded-md outline-none cursor-pointer"
                                                        style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)", color: "var(--text-primary)" }}>
                                                        {SIZE_OPTIONS.map((s) => <option key={s}>{s}</option>)}
                                                    </select>
                                                </div>
                                                <div>
                                                    <label className="text-xs font-semibold block mb-1" style={{ color: "var(--text-muted)" }}>Ponto de vista</label>
                                                    <select value={preset.pointOfView}
                                                        onChange={(e) => save(presets.map((pr) => pr.id === preset.id ? { ...pr, pointOfView: e.target.value } : pr))}
                                                        className="w-full px-2 py-1.5 text-xs rounded-md outline-none cursor-pointer"
                                                        style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)", color: "var(--text-primary)" }}>
                                                        {POV_OPTIONS.map((p) => <option key={p}>{p}</option>)}
                                                    </select>
                                                </div>
                                            </div>
                                            <div>
                                                <label className="text-xs font-semibold block mb-1.5" style={{ color: "var(--text-muted)" }}>Estrutura</label>
                                                <div className="flex flex-wrap gap-1">
                                                    {STRUCTURE_OPTIONS.map((s) => (
                                                        <button key={s} onClick={() => toggleStructure(preset.id, s)}
                                                            className="text-xs px-2 py-0.5 rounded-md transition-all"
                                                            style={{
                                                                background: preset.structure.includes(s) ? "var(--brand-primary-light)" : "var(--bg-surface)",
                                                                color: preset.structure.includes(s) ? "var(--brand-primary)" : "var(--text-muted)",
                                                                border: `1px solid ${preset.structure.includes(s) ? "var(--brand-primary)" : "var(--border-default)"}`,
                                                            }}>{s}</button>
                                                    ))}
                                                </div>
                                            </div>
                                            <div className="flex justify-end pt-1">
                                                <button onClick={() => setEditingId(null)} className="b2b-button-primary px-3 py-1.5 text-xs flex items-center gap-1.5">
                                                    <Check className="w-3 h-3" /> Salvar
                                                </button>
                                            </div>
                                        </div>
                                    )}
                                </div>
                            </div>
                        );
                    })}
                </div>

                {filtered.length === 0 && (
                    <div className="flex items-center justify-center py-20 text-center">
                        <div>
                            <SlidersHorizontal className="w-8 h-8 mx-auto mb-2" style={{ color: "var(--text-muted)" }} />
                            <p className="text-sm" style={{ color: "var(--text-muted)" }}>Nenhuma predefinição encontrada</p>
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
}
