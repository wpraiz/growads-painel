"use client";

import { use, useMemo } from "react";
import { useRouter } from "next/navigation";
import { useState, useRef, useEffect, useCallback } from "react";
import { analyzeSeo, type SeoAnalysis, type SeoCategory as SeoCat } from "@/lib/seo-analyzer";
import {
    ArrowLeft,
    FileText,
    List,
    Sparkles,
    BarChart3,
    Settings2,
    MessageSquare,
    Bold,
    Italic,
    Underline as UnderlineIcon,
    Strikethrough,
    Heading2,
    Heading3,
    Heading4,
    ListOrdered,
    ListIcon,
    Quote,
    Code,
    ImageIcon,
    Link2,
    ChevronRight,
    ChevronDown,
    X,
    Send,
    Check,
    Download,
    ExternalLink,
    AlertCircle,
    Replace,
    CornerDownLeft,
    Loader2,
    Type,
    User,
    Undo2,
    Redo2,
    AlignLeft,
    AlignCenter,
    AlignRight,
    Minus,
    Upload,
    Zap,
    Palette,
    Calendar,
} from "lucide-react";
import { useArticles, type EditorialStatus, type Article } from "@/lib/ArticleContext";
import { slugify } from "@/lib/slug";
import { generatedDescription, hasText, isLiveOnSite, publishRequest, publishedPatch, readSeo } from "@/lib/article";
import { ApiError } from "@/lib/api-error";
import { publishToWordPress, type PublishResponse, getBrandProfile, generateFeaturedImage, type BrandProfile } from "@/lib/api";
import { authFetch, getAuthHeaders } from "@/lib/auth-fetch";
import { useChat } from "@ai-sdk/react";
import { TextStreamChatTransport } from "ai";
import type { Editor } from "@tiptap/react";

// ─── Tiptap Imports ─────────────────────────────────────────────
import { useEditor, useEditorState, EditorContent, mergeAttributes } from "@tiptap/react";
import { BubbleMenu } from "@tiptap/react/menus";
import StarterKit from "@tiptap/starter-kit";
import LinkExtension from "@tiptap/extension-link";
import ImageExtension from "@tiptap/extension-image";
import UnderlineExtension from "@tiptap/extension-underline";
import Placeholder from "@tiptap/extension-placeholder";
import TextAlign from "@tiptap/extension-text-align";
import HorizontalRule from "@tiptap/extension-horizontal-rule";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import { DOMSerializer } from "@tiptap/pm/model";

/**
 * O HTML do artigo como sai do editor, para gravar, medir, exportar e enviar. Na tabela, volta
 * ao formato em que o artigo chega: a célula com um parágrafo só leva o texto direto, e as
 * linhas de cabeçalho do topo ficam no <thead>. Célula com mais blocos sai como está, e
 * cabeçalho que desce até os dados (rowspan) também.
 */
function articleHtml(editor: Editor): string {
    // Documento à parte: montar o HTML não busca de novo as imagens do artigo.
    const scratch = document.implementation.createHTMLDocument();
    const box = scratch.createElement("div");
    box.appendChild(DOMSerializer.fromSchema(editor.schema).serializeFragment(editor.state.doc.content, { document: scratch }));
    box.querySelectorAll("th, td").forEach((cell) => {
        const only = cell.childNodes.length === 1 ? cell.firstElementChild : null;
        if (only?.tagName === "P" && !only.attributes.length) only.replaceWith(...only.childNodes);
    });
    box.querySelectorAll("table").forEach((table) => {
        const body = table.tBodies[0];
        if (!body || table.tHead) return;
        const rows = Array.from(body.rows);
        const first = rows.findIndex((row) => Array.from(row.cells).some((cell) => cell.tagName !== "TH"));
        // Cabeçalho que desce até uma linha de dados (rowspan) fica onde está: a célula não atravessa do <thead> para o <tbody>.
        const reachesData = rows.slice(0, first).some((row, i) => Array.from(row.cells).some((cell) => cell.rowSpan === 0 || i + cell.rowSpan > first));
        if (first > 0 && !reachesData) table.insertBefore(scratch.createElement("thead"), body).append(...rows.slice(0, first));
    });
    return box.innerHTML;
}

/** O HTML a gravar: o editor vazio grava vazio, e não `<p></p>`. */
const editorHtml = (editor: Editor) => (editor.isEmpty ? "" : articleHtml(editor));

// ─── Toolbar Button ─────────────────────────────────────────────

function ToolbarBtn({
    icon: Icon,
    active,
    label,
    onClick,
    disabled,
}: {
    icon: React.ElementType;
    active?: boolean;
    label: string;
    onClick?: () => void;
    disabled?: boolean;
}) {
    return (
        <button
            title={label}
            aria-label={label}
            aria-pressed={active}
            onClick={onClick}
            disabled={disabled}
            className="shrink-0 p-1.5 rounded transition-colors flex items-center justify-center"
            style={{
                color: disabled ? 'var(--text-muted)' : active ? 'var(--brand-primary)' : 'var(--text-secondary)',
                background: active ? 'var(--bg-surface)' : 'transparent',
                cursor: disabled ? 'not-allowed' : 'pointer',
                opacity: disabled ? 0.4 : 1,
            }}
        >
            <Icon className="w-4 h-4" />
        </button>
    );
}

function ToolbarDivider() {
    return <div className="w-px h-5 mx-1 shrink-0" style={{ background: 'var(--border-default)' }} />;
}

/** Lightweight markdown → HTML for chatbot messages (no deps) */
function simpleMarkdown(text: string): string {
    let html = text
        // Escape HTML first
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    // Code blocks ```...```
    html = html.replace(/```(\w*)\n?([\s\S]*?)```/g, '<pre class="chat-code-block"><code>$2</code></pre>');
    // Inline code `...`
    html = html.replace(/`([^`]+)`/g, '<code class="chat-inline-code">$1</code>');
    // Bold **...**
    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    // Italic *...*
    html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    // Headers ### → h4, ## → h3
    html = html.replace(/^### (.+)$/gm, '<strong class="block mt-2 mb-1">$1</strong>');
    html = html.replace(/^## (.+)$/gm, '<strong class="block mt-3 mb-1 text-base">$1</strong>');
    // Bullet lists - item
    html = html.replace(/^- (.+)$/gm, '<span class="block pl-3">• $1</span>');
    // Numbered lists 1. item
    html = html.replace(/^(\d+)\. (.+)$/gm, '<span class="block pl-3">$1. $2</span>');
    return html;
}

// ─── SEO Score Ring ─────────────────────────────────────────────

function SeoScoreRing({ score, size = 80 }: { score: number; size?: number }) {
    const radius = (size / 2) - 8;
    const circumference = 2 * Math.PI * radius;
    const progress = (score / 100) * circumference;
    const color = score >= 80 ? "var(--success)" : score >= 60 ? "var(--warning)" : "var(--error)";
    const label = score >= 80 ? "Bom" : score >= 60 ? "Médio" : "Precisa melhorar";

    return (
        <div className="flex flex-col items-center gap-2">
            <div className="relative" style={{ width: size, height: size }}>
                <svg className="w-full h-full -rotate-90" viewBox={`0 0 ${size} ${size}`}>
                    <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--border-strong)" strokeWidth="5" />
                    <circle
                        cx={size / 2} cy={size / 2} r={radius} fill="none" stroke={color} strokeWidth="5"
                        strokeLinecap="round"
                        strokeDasharray={circumference}
                        strokeDashoffset={circumference - progress}
                        className="transition-all duration-1000"
                    />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                    <span className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{score}%</span>
                </div>
            </div>
            <div className="flex items-center gap-1.5">
                <span className="text-xs font-medium" style={{ color }}>Nota</span>
                <span className="text-xs font-semibold" style={{ color }}>{label}</span>
            </div>
        </div>
    );
}

// ─── SEO Category Item ──────────────────────────────────────────

function SeoCategoryRow({ category }: { category: SeoCat }) {
    const [open, setOpen] = useState(false);
    const passed = category.checks.filter((c) => c.passed).length;
    const total = category.checks.length;
    const pct = Math.round(category.score * 100);
    const variant = pct >= 80 ? "good" : pct >= 50 ? "warn" : "error";
    const colors = { good: "text-emerald-400", warn: "text-amber-400", error: "text-red-400" };
    const bgColors = { good: "bg-emerald-500/10", warn: "bg-amber-500/10", error: "bg-red-500/10" };

    return (
        <div>
            <div
                role="button"
                tabIndex={0}
                onClick={() => setOpen(!open)}
                onKeyDown={(e) => e.key === "Enter" && setOpen(!open)}
                className="w-full flex items-center justify-between px-3 py-2.5 rounded-lg transition-colors text-left cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
                onMouseEnter={(e) => e.currentTarget.style.background = 'var(--bg-surface)'}
                onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
            >
                <span className="text-sm" style={{ color: 'var(--text-secondary)' }}>{category.label}</span>
                <div className="flex items-center gap-2">
                    <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${bgColors[variant]} ${colors[variant]}`}>
                        {passed}/{total}
                    </span>
                    {open ? <ChevronDown className="w-3.5 h-3.5" style={{ color: 'var(--text-muted)' }} /> : <ChevronRight className="w-3.5 h-3.5" style={{ color: 'var(--text-muted)' }} />}
                </div>
            </div>
            {open && (
                <div className="px-3 pb-2 space-y-1">
                    {category.checks.map((check, i) => (
                        <div key={i} className="flex items-start gap-2 py-1.5 px-2">
                            {check.passed ? (
                                <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                            ) : (
                                <AlertCircle className="w-3.5 h-3.5 text-red-400 shrink-0 mt-0.5" />
                            )}
                            <div className="flex-1 min-w-0">
                                <p className="text-xs" style={{ color: check.passed ? 'var(--text-muted)' : 'var(--text-primary)', fontWeight: check.passed ? 400 : 500 }}>
                                    {check.label}
                                </p>
                                <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>{check.detail}</p>
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}

// ─── Floating Widget Button ─────────────────────────────────────

function FloatingWidgetBtn({
    icon: Icon,
    active,
    onClick,
    label,
}: {
    icon: React.ElementType;
    active?: boolean;
    onClick: () => void;
    label: string;
}) {
    return (
        <button
            onClick={onClick}
            title={label}
            className="w-10 h-10 flex items-center justify-center rounded-xl transition-all"
            style={{
                background: active ? 'var(--bg-elevated)' : 'transparent',
                color: active ? 'var(--brand-primary)' : 'var(--text-muted)',
                boxShadow: active ? '0 2px 8px rgba(0,0,0,0.15)' : 'none',
            }}
        >
            <Icon className="w-[18px] h-[18px]" />
        </button>
    );
}

// ─── Slide-in Panels ────────────────────────────────────────────

// ─── Tabela do artigo ────────────────────────────────────────
// Sem estes nós o editor colava as células num parágrafo só, e era isso que ia salvo e publicado.
// A célula guarda blocos, como o editor espera: com texto direto nela, um parágrafo colado, uma
// lista ou um Enter partiam a tabela. Quem devolve o formato de artigo é `articleHtml`, na saída.
// Aqui a tabela só deixa de levar a largura mínima, o <colgroup> e o colspan/rowspan de valor 1.
const cellSpan = (name: "colspan" | "rowspan") => ({
    default: 1,
    renderHTML: (attributes: Record<string, unknown>) => (Number(attributes[name]) > 1 ? { [name]: attributes[name] } : {}),
});
const ArticleTable = Table.extend({
    renderHTML({ HTMLAttributes }) {
        return ["table", mergeAttributes(this.options.HTMLAttributes, HTMLAttributes), ["tbody", 0]];
    },
});
const ArticleTableCell = TableCell.extend({
    addAttributes() {
        return { ...this.parent?.(), colspan: cellSpan("colspan"), rowspan: cellSpan("rowspan") };
    },
});
const ArticleTableHeader = TableHeader.extend({
    addAttributes() {
        return { ...this.parent?.(), colspan: cellSpan("colspan"), rowspan: cellSpan("rowspan") };
    },
});

type PanelType = null | "askAi" | "seoScore" | "outline" | "settings";

// Um transporte só, fora do componente. O contexto do artigo vai no envio (`handleSend`).
const chatTransport = new TextStreamChatTransport({
    api: "/api/chat",
    prepareSendMessagesRequest: async ({ messages, body, headers, ...rest }) => ({
        ...rest,
        body: { messages, ...body },
        headers: { ...(headers as Record<string, string>), ...(await getAuthHeaders()) },
    }),
});

function AskAiPanel({
    onClose,
    editor,
    selectedText,
    articleTitle,
}: {
    onClose: () => void;
    editor: Editor | null;
    selectedText: string;
    articleTitle: string;
}) {
    const messagesEndRef = useRef<HTMLDivElement>(null);
    const inputRef = useRef<HTMLInputElement>(null);
    const [inputValue, setInputValue] = useState("");

    const { messages, sendMessage, status, error: chatError } = useChat({ transport: chatTransport });

    const isStreaming = status === "streaming" || status === "submitted";

    // Auto-scroll on new messages
    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [messages]);

    // Helper to extract text from message parts
    const getMessageText = useCallback((m: typeof messages[number]): string => {
        // Fallback for different AI SDK message shapes
        if ('content' in m && typeof m.content === 'string') return m.content;
        if (!m.parts) return "";

        return m.parts
            .filter((p): p is { type: "text"; text: string } => p.type === "text")
            .map((p) => p.text)
            .join("");
    }, []);

    // Replace selection in Tiptap with AI response
    const handleReplace = useCallback((content: string) => {
        if (!editor) return;
        const { from, to } = editor.state.selection;
        if (from !== to) {
            editor.chain().focus().deleteRange({ from, to }).insertContent(content).run();
        } else {
            editor.chain().focus().insertContent(content).run();
        }
    }, [editor]);

    // Send message
    const handleSend = useCallback((text?: string) => {
        const msg = text || inputValue.trim();
        if (!msg || isStreaming) return;
        sendMessage({ text: msg }, {
            body: {
                selectedText: selectedText || undefined,
                articleContent: editor?.getText() || undefined,
                articleTitle: articleTitle || undefined,
            },
        });
        setInputValue("");
    }, [inputValue, isStreaming, sendMessage, selectedText, editor, articleTitle]);

    // Quick actions
    const quickActions = [
        { label: "Aprofundar a seção", action: "expand", icon: Zap, color: 'text-amber-400' },
        { label: "Tom mais formal", action: "formal", icon: User },
        { label: "Tornar mais conciso", action: "concise", icon: Minus },
        { label: "Escrever uma chamada para ação", action: "cta", icon: Zap },
    ];

    return (
        <div className="flex flex-col h-full" style={{ background: 'var(--bg-surface)' }}>
            {/* Header */}
            <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: 'var(--border-default)', background: 'var(--bg-elevated)' }}>
                <div className="flex items-center gap-2">
                    <Sparkles className="w-4 h-4" style={{ color: 'var(--brand-primary)' }} />
                    <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Assistente IA</span>
                </div>
                <button onClick={onClose} aria-label="Fechar painel" className="flex h-10 w-10 items-center justify-center" style={{ color: 'var(--text-muted)' }}>
                    <ChevronRight className="w-4 h-4" />
                </button>
            </div>

            {/* Selection Context Badge */}
            {selectedText && (
                <div className="px-4 py-2 border-b" style={{ borderColor: 'var(--border-default)', background: 'var(--brand-primary-subtle, var(--bg-surface))' }}>
                    <div className="flex items-center gap-2">
                        <Type className="w-3 h-3 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                        <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--brand-primary)' }}>Contexto selecionado</span>
                    </div>
                    <p className="text-xs mt-1 line-clamp-2 leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                        {selectedText.length > 120 ? `${selectedText.slice(0, 120)}...` : selectedText}
                    </p>
                    <div className="flex gap-2 mt-2">
                        <button
                            onClick={() => handleSend("Aprofunde este texto com mais detalhes e exemplos, sem inventar números nem fontes.")}
                            className="flex-1 py-1 rounded bg-amber-500/10 text-amber-500 text-xs font-bold uppercase border border-amber-500/20 hover:bg-amber-500/20 transition-all"
                        >
                            Aprofundar
                        </button>
                        <button
                            onClick={() => handleSend("Reescreva de forma mais concisa.")}
                            className="flex-1 py-1 rounded bg-neutral-800 text-neutral-400 text-xs font-bold uppercase border border-neutral-700"
                        >
                            Resumir
                        </button>
                    </div>
                </div>
            )}

            {/* Messages */}
            <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
                {messages.length === 0 && (
                    <div>
                        <div className="rounded-lg p-3 mb-4" style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)' }}>
                            <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
                                Sou seu editor com IA. Selecione texto no artigo e peça para reescrever, melhorar ou transformar.
                            </p>
                        </div>
                        <div className="space-y-1.5">
                            <span className="text-xs uppercase tracking-wider font-semibold" style={{ color: 'var(--text-muted)' }}>Ações rápidas</span>
                            {quickActions.map((btn) => (
                                <button
                                    key={btn.label}
                                    onClick={() => {
                                        handleSend(btn.label);
                                    }}
                                    className="w-full flex items-center justify-between px-3 py-2 text-xs rounded-lg transition-colors"
                                    style={{ color: 'var(--text-secondary)' }}
                                    onMouseEnter={e => e.currentTarget.style.background = 'var(--bg-elevated)'}
                                    onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                                >
                                    <div className="flex items-center gap-2">
                                        <btn.icon className={`w-3.5 h-3.5 ${btn.color || 'text-neutral-500'}`} />
                                        {btn.label}
                                    </div>
                                </button>
                            ))}
                        </div>
                    </div>
                )}

                {chatError && (
                    <p role="alert" className="text-sm" style={{ color: 'var(--warning)' }}>
                        O assistente não respondeu. Confira a chave de IA do painel e tente de novo.
                    </p>
                )}

                {messages.map((m) => {
                    const text = getMessageText(m);
                    return (
                        <div key={m.id} className={`flex gap-2 ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                            {m.role === "assistant" && (
                                <div className="w-6 h-6 rounded-md flex items-center justify-center shrink-0 mt-0.5" style={{ background: 'var(--brand-primary-light)' }}>
                                    <Sparkles className="w-3 h-3" style={{ color: 'var(--brand-primary)' }} />
                                </div>
                            )}
                            <div className={`max-w-[85%] rounded-xl px-3 py-2 ${m.role === "user" ? "rounded-br-sm" : "rounded-bl-sm"}`}
                                style={{ background: m.role === "user" ? 'var(--brand-primary)' : 'var(--bg-elevated)', color: m.role === "user" ? 'var(--on-brand)' : 'var(--text-primary)', border: m.role === "user" ? 'none' : '1px solid var(--border-default)' }}>
                                <div className="text-sm whitespace-pre-wrap leading-relaxed prose-chat"
                                    dangerouslySetInnerHTML={{ __html: simpleMarkdown(text) }} />

                                {/* Replace / Insert buttons for AI responses */}
                                {m.role === "assistant" && !isStreaming && text.length > 0 && (
                                    <div className="flex items-center gap-1.5 mt-2 pt-2" style={{ borderTop: '1px solid var(--border-default)' }}>
                                        {selectedText && (
                                            <button
                                                onClick={() => handleReplace(text)}
                                                className="flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md transition-colors"
                                                style={{ color: 'var(--brand-primary)', background: 'var(--brand-primary-light)' }}
                                            >
                                                <Replace className="w-3 h-3" />
                                                Substituir seleção
                                            </button>
                                        )}
                                        <button
                                            onClick={() => handleReplace(text)}
                                            className="flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-md transition-colors"
                                            style={{ color: 'var(--text-secondary)', background: 'var(--bg-surface)' }}
                                        >
                                            <CornerDownLeft className="w-3 h-3" />
                                            Inserir no cursor
                                        </button>
                                    </div>
                                )}
                            </div>
                            {m.role === "user" && (
                                <div className="w-6 h-6 rounded-md flex items-center justify-center shrink-0 mt-0.5" style={{ background: 'var(--bg-muted)' }}>
                                    <User className="w-3 h-3" style={{ color: 'var(--text-muted)' }} />
                                </div>
                            )}
                        </div>
                    );
                })}

                {isStreaming && messages[messages.length - 1]?.role !== "assistant" && (
                    <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--text-muted)' }}>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" style={{ color: 'var(--brand-primary)' }} />
                        Pensando...
                    </div>
                )}
                <div ref={messagesEndRef} />
            </div>

            {/* Input */}
            <form
                onSubmit={(e) => { e.preventDefault(); handleSend(); }}
                className="px-4 py-3 border-t"
                style={{ borderColor: 'var(--border-default)', background: 'var(--bg-elevated)' }}
            >
                <div className="flex items-center gap-2 rounded-lg px-3 py-2" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                    <input
                        ref={inputRef}
                        type="text"
                        value={inputValue}
                        onChange={(e) => setInputValue(e.target.value)}
                        placeholder={selectedText ? "O que devo fazer com este texto?" : "Pergunte sobre o artigo..."}
                        className="flex-1 bg-transparent text-sm focus:outline-none"
                        style={{ color: 'var(--text-primary)' }}
                        disabled={isStreaming}
                    />
                    <button
                        type="submit"
                        aria-label="Enviar pergunta"
                        disabled={isStreaming || !inputValue.trim()}
                        className="disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
                        style={{ color: 'var(--brand-primary)' }}
                    >
                        <Send className="w-4 h-4" />
                    </button>
                </div>
            </form>
        </div>
    );
}

function SeoScorePanel({ onClose, analysis, keyword }: { onClose: () => void; analysis: SeoAnalysis; keyword: string }) {
    return (
        <div className="flex flex-col h-full">
            <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: 'var(--border-default)' }}>
                <div className="flex items-center gap-2">
                    <BarChart3 className="w-4 h-4" style={{ color: 'var(--text-muted)' }} />
                    <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Pontuação SEO</span>
                </div>
                <button onClick={onClose} aria-label="Fechar painel" className="flex h-10 w-10 items-center justify-center" style={{ color: 'var(--text-muted)' }}><ChevronRight className="w-4 h-4" /></button>
            </div>
            <div className="flex-1 overflow-y-auto px-4 py-5">
                <SeoScoreRing score={analysis.score} />
                <p className="mt-2 text-xs text-center" style={{ color: 'var(--text-muted)' }}>
                    {analysis.categories.some((c) => c.label === "Qualidade do texto")
                        ? "Metade é a checagem da página, metade a avaliação da IA sobre o texto."
                        : "Checagem da página."}
                </p>
                <div className="mt-5 space-y-1">
                    <div className="flex items-center justify-between px-3 py-2 rounded-lg" style={{ background: 'var(--bg-surface)' }}>
                        <span className="text-xs" style={{ color: 'var(--text-muted)' }}>Palavra-chave</span>
                        <span className="text-xs font-medium max-w-[160px] truncate" style={{ color: 'var(--text-primary)' }}>{keyword}</span>
                    </div>
                    <div className="flex items-center justify-between px-3 py-2 rounded-lg" style={{ background: 'var(--bg-surface)' }}>
                        <span className="text-xs" style={{ color: 'var(--text-muted)' }}>Palavras</span>
                        <span className="text-xs font-medium" style={{ color: 'var(--text-primary)' }}>{analysis.wordCount.toLocaleString("pt-BR")}</span>
                    </div>
                </div>
                <div className="mt-3 space-y-0.5">
                    {analysis.categories.map((cat, i) => (
                        <SeoCategoryRow key={i} category={cat} />
                    ))}
                </div>
            </div>
        </div>
    );
}

type KeywordBrief = Record<string, unknown>;

/** Termos que a pauta pediu, sem repetir. */
function briefTerms(brief: KeywordBrief): string[] {
    const listed = [brief.title_terms, brief.h1_terms, brief.h2_terms].flatMap((v) => (Array.isArray(v) ? v : []));
    const counted = [brief.basic_terms, brief.extended_terms].flatMap((v) => (v && typeof v === "object" ? Object.keys(v) : []));
    return [...new Set([...listed, ...counted].filter((t): t is string => typeof t === "string" && t.trim() !== ""))];
}

function briefNumbers(brief: KeywordBrief): [string, unknown][] {
    const shown = ["difficulty", "volume", "cpc", "competition", "avg_word_count", "recommended_word_count", "recommended_h2_count"];
    return Object.entries(brief).filter(([key]) => shown.includes(key));
}

function hasBriefData(brief: KeywordBrief): boolean {
    return Boolean(brief.focus_keyword) || briefTerms(brief).length > 0 || briefNumbers(brief).length > 0
        || (Array.isArray(brief.gaps) && brief.gaps.length > 0);
}

function SeoSettingsPanel({ onClose, article, onRegenerate, updateArticle }: { onClose: () => void; article: Article; onRegenerate: () => void; updateArticle: (id: string, data: Partial<Article>) => void }) {
    const saved = readSeo(article);
    const autoSlug = slugify(article.title);

    const [seoOpen, setSeoOpen] = useState(true);
    const [seoKeyword, setSeoKeyword] = useState(article.keyword || "");
    const [seoTitle, setSeoTitle] = useState(saved.title);
    const [seoSlug, setSeoSlug] = useState(saved.slug);
    // nulo = a pessoa não mexeu; a pauta pode chegar com o painel já aberto
    const [typedDescription, setSeoDescription] = useState<string | null>(null);
    const seoDescription = typedDescription ?? saved.description;
    const shownTitle = seoTitle || article.title;

    const handleSeoSave = () => {
        const slug = slugify(seoSlug);
        setSeoSlug(slug);
        updateArticle(article.id, {
            keyword: seoKeyword,
            metadata: {
                ...article.metadata,
                // a descrição gerada não é gravada como escolha: gerar de novo a atualiza
                seo: {
                    title: seoTitle.trim(),
                    slug,
                    description: seoDescription.trim() === generatedDescription(article) ? "" : seoDescription.trim(),
                },
            },
        });
    };

    return (
        <div className="flex flex-col h-full">
            <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: 'var(--border-default)' }}>
                <div className="flex items-center gap-2">
                    <Settings2 className="w-4 h-4" style={{ color: 'var(--text-muted)' }} />
                    <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>SEO e Configurações</span>
                </div>
                <button onClick={onClose} aria-label="Fechar painel" className="flex h-10 w-10 items-center justify-center" style={{ color: 'var(--text-muted)' }}><ChevronRight className="w-4 h-4" /></button>
            </div>
            <div className="flex-1 overflow-y-auto px-4 py-4">
                {/* Botão Regerar */}
                <div className="mb-6">
                    <button
                        onClick={onRegenerate}
                        disabled={article.generationStatus === "generating"}
                        className="w-full flex items-center justify-center gap-2 py-3 rounded-lg border border-dashed transition-all hover:bg-emerald-500/5 hover:border-emerald-500/50 group"
                        style={{ borderColor: 'var(--border-default)', color: 'var(--text-secondary)' }}
                    >
                        {article.generationStatus === "generating" ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                            <Sparkles className="w-4 h-4 group-hover:text-emerald-400" />
                        )}
                        <span className="text-xs font-semibold uppercase tracking-wider">Gerar o artigo de novo</span>
                    </button>
                    <p className="text-xs text-center mt-2" style={{ color: 'var(--text-muted)' }}>
                        O texto é escrito outra vez, com a mesma palavra-chave, e substitui o atual.
                    </p>
                </div>

                <div className="mb-5">
                    <button
                        className="w-full flex items-center justify-between py-2"
                        onClick={() => setSeoOpen((v) => !v)}
                    >
                        <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>Título e descrição SEO</span>
                        {seoOpen ? (
                            <ChevronDown className="w-3.5 h-3.5" style={{ color: 'var(--text-muted)' }} />
                        ) : (
                            <ChevronRight className="w-3.5 h-3.5" style={{ color: 'var(--text-muted)' }} />
                        )}
                    </button>
                    {seoOpen && (
                        <div className="space-y-3 mt-2">
                            <div>
                                <label htmlFor="seo-keyword" className="b2b-label">Palavra-chave principal</label>
                                <input
                                    id="seo-keyword"
                                    type="text"
                                    value={seoKeyword}
                                    onChange={(e) => setSeoKeyword(e.target.value)}
                                    onBlur={handleSeoSave}
                                    className="b2b-input w-full px-2.5 py-1.5 text-xs"
                                />
                            </div>
                            <div>
                                <div className="flex justify-between mb-1">
                                    <label htmlFor="seo-title" className="b2b-label">Título meta</label>
                                    <span className="text-xs" style={{ color: shownTitle.length > 60 ? 'var(--error)' : 'var(--text-muted)' }}>{shownTitle.length}/60</span>
                                </div>
                                <input
                                    id="seo-title"
                                    type="text"
                                    value={seoTitle}
                                    onChange={(e) => setSeoTitle(e.target.value)}
                                    onBlur={handleSeoSave}
                                    maxLength={200}
                                    placeholder={article.title}
                                    className="b2b-input w-full px-2.5 py-1.5 text-xs"
                                />
                            </div>
                            <div>
                                <div className="flex justify-between mb-1">
                                    <label htmlFor="seo-slug" className="b2b-label">Slug</label>
                                    <span className="text-xs" style={{ color: 'var(--text-muted)' }}>Caminho URL</span>
                                </div>
                                <input
                                    id="seo-slug"
                                    type="text"
                                    value={seoSlug}
                                    onChange={(e) => setSeoSlug(e.target.value)}
                                    onBlur={handleSeoSave}
                                    maxLength={200}
                                    placeholder={autoSlug}
                                    className="b2b-input w-full px-2.5 py-1.5 text-xs font-mono"
                                />
                            </div>
                            <div>
                                <div className="flex justify-between mb-1">
                                    <label htmlFor="seo-description" className="b2b-label">Meta descrição</label>
                                    <span className="text-xs" style={{ color: seoDescription.length > 160 ? 'var(--error)' : 'var(--text-muted)' }}>{seoDescription.length}/160</span>
                                </div>
                                <textarea
                                    id="seo-description"
                                    rows={3}
                                    className="b2b-input w-full px-2.5 py-1.5 text-xs resize-none"
                                    value={seoDescription}
                                    onChange={(e) => setSeoDescription(e.target.value)}
                                    onBlur={handleSeoSave}
                                    maxLength={500}
                                    placeholder="Resumo de até 160 caracteres que aparece no Google"
                                />
                            </div>
                            <button
                                onClick={handleSeoSave}
                                className="w-full py-1.5 text-xs rounded-lg font-semibold transition-opacity hover:opacity-80"
                                style={{ background: 'var(--brand-primary)', color: 'var(--on-brand)' }}
                            >
                                Salvar SEO
                            </button>
                        </div>
                    )}
                </div>

                {/* Prévia no Google */}
                <div className="mb-5 p-3 rounded-lg" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                    <span className="text-xs uppercase tracking-wider block mb-2" style={{ color: 'var(--text-muted)' }}>Prévia no Google</span>
                    <p className="text-sm font-medium mb-0.5 truncate" style={{ color: 'var(--info)' }}>{shownTitle}</p>
                    <p className="text-xs text-emerald-500 mb-1 break-all">/{slugify(seoSlug) || autoSlug}</p>
                    <p className="text-xs line-clamp-2" style={{ color: 'var(--text-muted)' }}>{seoDescription || "Sem descrição: o buscador escolhe um trecho do texto."}</p>
                </div>

                <div className="py-2.5 border-t" style={{ borderColor: 'var(--border-default)' }}>
                    <span className="text-xs font-semibold uppercase tracking-wider block mb-2" style={{ color: 'var(--text-muted)' }}>Imagem destacada</span>
                    {article.imageUrl ? (
                        <div className="relative group rounded-lg overflow-hidden" style={{ border: '1px solid var(--border-default)' }}>
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                                src={article.imageUrl}
                                alt={article.title}
                                className="w-full h-32 object-cover"
                                onError={(e) => { e.currentTarget.style.display = 'none'; }}
                            />
                            <div className="absolute inset-0 bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                                <a
                                    href={article.imageUrl}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="text-xs px-2 py-1 rounded bg-black/60 text-white"
                                >
                                    Abrir tamanho completo
                                </a>
                            </div>
                        </div>
                    ) : (
                        <div className="w-full h-24 rounded-lg border border-dashed flex items-center justify-center" style={{ borderColor: 'var(--border-default)' }}>
                            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>Gerada na publicação</p>
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}

// ─── Outline Panel (Auto-extracted from headings) ───────────────

interface OutlineHeading {
    level: number;
    text: string;
    id: string;
}

function OutlinePanel({ onClose, headings }: { onClose: () => void; headings: OutlineHeading[] }) {
    return (
        <div className="flex flex-col h-full">
            <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: 'var(--border-default)' }}>
                <div className="flex items-center gap-2">
                    <List className="w-4 h-4" style={{ color: 'var(--text-muted)' }} />
                    <span className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>Sumário</span>
                    <span className="text-xs px-1.5 py-0.5 rounded" style={{ color: 'var(--text-muted)', background: 'var(--bg-surface)' }}>{headings.length}</span>
                </div>
                <button onClick={onClose} aria-label="Fechar painel" className="flex h-10 w-10 items-center justify-center" style={{ color: 'var(--text-muted)' }}><ChevronRight className="w-4 h-4" /></button>
            </div>
            <div className="flex-1 overflow-y-auto px-2 py-3">
                {headings.length === 0 ? (
                    <p className="text-sm px-3 py-4" style={{ color: 'var(--text-muted)' }}>Nenhum título encontrado no artigo.</p>
                ) : (
                    <nav className="space-y-0.5">
                        {headings.map((h, i) => (
                            <button
                                key={`${h.id}-${i}`}
                                className="w-full text-left px-3 py-1.5 text-sm rounded-md transition-colors truncate"
                                style={{ paddingLeft: `${(h.level - 1) * 12 + 12}px`, color: 'var(--text-secondary)' }}
                                onMouseEnter={(e) => e.currentTarget.style.background = 'var(--bg-surface)'}
                                onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
                            >
                                <span className="text-xs font-mono mr-1.5" style={{ color: 'var(--text-muted)' }}>H{h.level}</span>
                                {h.text}
                            </button>
                        ))}
                    </nav>
                )}
            </div>
        </div>
    );
}

// ─── Main Editor ────────────────────────────────────────────────

export default function EditorPage({ params }: { params: Promise<{ id: string }> }) {
    const { id } = use(params);
    const router = useRouter();
    const { articles, updateArticle, startGeneration, getArticleById, sendInTurn } = useArticles();
    const article = articles.find((a) => a.id === id);

    const [activeTab, setActiveTab] = useState<"content" | "outline" | "serp" | "serpKnowledge" | "brand">("content");
    const [activePanel, setActivePanel] = useState<PanelType>(null);
    const [editableTitle, setEditableTitle] = useState(article?.title || "");
    const [selectedText, setSelectedText] = useState("");
    const [isGeneratingImage, setIsGeneratingImage] = useState(false);
    const [isPublishing, setIsPublishing] = useState(false);
    const [publishResult, setPublishResult] = useState<PublishResponse | null>(null);
    const [publishError, setPublishError] = useState<string | null>(null);
    const [chosenMode, setPublishMode] = useState<"draft" | "publish" | "future" | null>(null);
    // post que já está no ar não aceita voltar a rascunho: o botão começa atualizando
    const isLive = isLiveOnSite(article);
    const publishMode = chosenMode ?? (isLive ? "publish" : "draft");
    const [scheduleDate, setScheduleDate] = useState("");
    // o envio atualizou um post que já existia (o aviso não diz "criado")
    const [publishUpdated, setPublishUpdated] = useState(false);
    const [showPublishMenu, setShowPublishMenu] = useState(false);
    const [brandProfile, setBrandProfile] = useState<BrandProfile | null>(null);
    const titleRef = useRef<HTMLTextAreaElement>(null);
    const publishMenuButtonRef = useRef<HTMLButtonElement>(null);
    useEffect(() => {
        if (!showPublishMenu) return;
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key !== "Escape") return;
            setShowPublishMenu(false);
            publishMenuButtonRef.current?.focus();
        };
        document.addEventListener("keydown", onKeyDown);
        return () => document.removeEventListener("keydown", onKeyDown);
    }, [showPublishMenu]);
    const resultTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

    // ─── Inline Modal State ──────────────────────────────────────
    const [linkModal, setLinkModal] = useState<{ open: boolean; url: string }>({ open: false, url: "" });
    const [imageModal, setImageModal] = useState<{ open: boolean; url: string; alt: string }>({ open: false, url: "", alt: "" });
    const [imageTab, setImageTab] = useState<"upload" | "url">("upload");
    const [isUploading, setIsUploading] = useState(false);
    const [uploadError, setUploadError] = useState<string | null>(null);
    const linkInputRef = useRef<HTMLInputElement>(null);
    const imageInputRef = useRef<HTMLInputElement>(null);
    const fileInputRef = useRef<HTMLInputElement>(null);

    const contentLoadedRef = useRef(false);
    const prevGenStatusRef = useRef<string | undefined>(undefined);

    // ─── Tiptap Editor Instance ─────────────────────────────────
    const editor = useEditor({
        immediatelyRender: false,
        extensions: [
            StarterKit.configure({
                heading: { levels: [2, 3, 4] },
                horizontalRule: false,
                link: false,       // configured explicitly below
                underline: false,  // configured explicitly below
            }),
            UnderlineExtension,
            LinkExtension.configure({
                openOnClick: false,
                HTMLAttributes: { class: "text-blue-400 underline underline-offset-2 cursor-pointer" },
            }),
            ImageExtension.configure({
                HTMLAttributes: { class: "rounded-lg max-w-full" },
            }),
            Placeholder.configure({
                placeholder: "Comece a escrever seu artigo...",
            }),
            TextAlign.configure({
                types: ["heading", "paragraph"],
            }),
            HorizontalRule,
            ArticleTable,
            TableRow,
            ArticleTableHeader,
            ArticleTableCell,
        ],
        content: article?.htmlContent || "",
        editorProps: {
            attributes: {
                class: "prose-ga focus:outline-none min-h-[400px]",
                "aria-label": "Texto do artigo",
            },
        },
        onUpdate: ({ editor: ed }) => {
            // Save HTML back to article context on every change
            updateArticle(id, { htmlContent: editorHtml(ed) });
        },
        onSelectionUpdate: ({ editor: ed }) => {
            // Capture selected text for Ask AI context
            const { from, to } = ed.state.selection;
            if (from !== to) {
                const text = ed.state.doc.textBetween(from, to, " ");
                setSelectedText(text);
            } else {
                setSelectedText("");
            }
        },
    });

    // ─── Content Sync ─────────────────────────────────────────────
    // When article transitions from generating → generated, or during generation,
    // sync content smoothly without breaking HTML tags.
    useEffect(() => {
        const prev = prevGenStatusRef.current;
        const curr = article?.generationStatus;
        prevGenStatusRef.current = curr;

        // Artigo que chega depois de o editor existir (recarga ou link direto):
        // sem isto o editor abre vazio e a primeira tecla grava por cima do texto salvo.
        if (editor && article?.htmlContent && !contentLoadedRef.current) {
            contentLoadedRef.current = true;
            if (editor.isEmpty) editor.commands.setContent(article.htmlContent, { emitUpdate: false });
        }

        // Texto novo chegou (generating → generated): entra inteiro, para não quebrar o HTML
        if (editor && article?.htmlContent && prev === "generating" && curr === "generated") {
            editor.commands.setContent(article.htmlContent, { emitUpdate: false });
            return;
        }

        // During generation, sync bulk content
        if (article && editor && article.htmlContent && article.generationStatus === "generating") {
            const currentHtml = articleHtml(editor);
            if (currentHtml !== article.htmlContent) {
                editor.commands.setContent(article.htmlContent, { emitUpdate: false });
            }
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [article?.htmlContent, article?.generationStatus, editor]);

    // Fetch Brand Profile for the sidebar/tabs
    useEffect(() => {
        getBrandProfile()
            .then((profile) => {
                if (profile.is_configured) setBrandProfile(profile);
            })
            .catch((err) => console.error("Failed to load brand profile in editor:", err));
    }, []);

    // Focus link/image inputs when modals open
    useEffect(() => {
        if (linkModal.open) setTimeout(() => linkInputRef.current?.focus(), 50);
    }, [linkModal.open]);
    useEffect(() => {
        if (imageModal.open) setTimeout(() => imageInputRef.current?.focus(), 50);
    }, [imageModal.open]);

    // Quando o artigo muda no contexto, o campo de título acompanha.
    const [titleSource, setTitleSource] = useState(article);
    if (article !== titleSource) {
        setTitleSource(article);
        if (article) setEditableTitle(article.title);
    }

    // O documento muda também por código (carga e geração), sem disparar `onUpdate`.
    const stateDoc = useEditorState({
        editor,
        selector: ({ editor: ed }) => ed?.state.doc ?? null,
        equalityFn: Object.is,
    });
    // `useEditorState` nasce com o editor nulo (`immediatelyRender: false`) e só renova a
    // leitura na primeira transação. Artigo aberto pela lista já chega com o texto e não
    // gera transação: sem ler o editor direto, Sumário e SEO ficam vazios até a primeira tecla.
    const editorDoc = stateDoc ?? editor?.state.doc ?? null;

    // ─── Extract Headings for Outline ───────────────────────────
    const headings: OutlineHeading[] = useMemo(() => {
        const result: OutlineHeading[] = [];
        editorDoc?.descendants((node, pos) => {
            if (node.type.name === "heading") {
                result.push({
                    level: node.attrs.level as number,
                    text: node.textContent,
                    id: `heading-${pos}`,
                });
            }
        });
        return result;
    }, [editorDoc]);

    // ─── Live SEO Analysis (must be before early return to respect hook order) ──
    const seoAnalysis = useMemo(() => {
        const kw = article?.keyword ?? "";
        const title = editableTitle || article?.title || "";
        if (!editor) return analyzeSeo("", kw, article?.seoReview, title);
        return analyzeSeo(articleHtml(editor), kw, article?.seoReview, title);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [editor, editorDoc, article?.keyword, article?.seoReview, editableTitle]);

    // ─── Auto-generate featured image when article generation completes ──
    useEffect(() => {
        // Auto-generate image when generation is done and no image exists
        if (
            article &&
            !article.imageUrl &&
            article.generationStatus === "generated" &&
            !isGeneratingImage
        ) {
            // Small delay to avoid race conditions with content reveal
            const timer = setTimeout(() => {
                (async () => {
                    setIsGeneratingImage(true);
                    try {
                        const { image_url } = await generateFeaturedImage(article.title);
                        updateArticle(id, { imageUrl: image_url });
                    } catch (err) {
                        console.error("Auto image generation failed:", err);
                    } finally {
                        setIsGeneratingImage(false);
                    }
                })();
            }, 2000);
            return () => clearTimeout(timer);
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [article?.generationStatus, article?.imageUrl]);

    const wordCount = seoAnalysis.wordCount;

    // O que impede o envio agora, escrito na tela.
    const publishBlocked = !editor?.getText().trim()
        ? (article?.generationStatus === "generating"
            ? "O artigo ainda está sendo escrito."
            : "Sem texto no artigo: escreva ou gere o texto para enviar ao WordPress.")
        : isGeneratingImage
            ? "Gerando a imagem destacada: o envio libera quando ela chegar."
            : "";

    if (!article) {
        return (
            <div className="flex items-center justify-center h-full">
                <div className="text-center">
                    <h2 className="text-lg font-semibold mb-2" style={{ color: 'var(--text-secondary)' }}>Artigo não encontrado</h2>
                    <p className="text-sm mb-4" style={{ color: 'var(--text-muted)' }}>Ele pode ter sido apagado, ou o endereço está errado.</p>
                    <button onClick={() => router.push("/planner")} className="b2b-button-secondary px-4 py-2 text-sm">
                        Voltar aos artigos
                    </button>
                </div>
            </div>
        );
    }

    const handleGenerateImage = async () => {
        if (!article || isGeneratingImage) return;
        setIsGeneratingImage(true);
        try {
            const { image_url } = await generateFeaturedImage(article.title);
            updateArticle(id, { imageUrl: image_url });
        } catch (err) {
            console.error("Failed to generate image:", err);
            setPublishError(err instanceof Error ? err.message : "A imagem não foi gerada.");
            setTimeout(() => setPublishError(null), 5000);
        } finally {
            setIsGeneratingImage(false);
        }
    };

    const handleRegenerate = async () => {
        if (!article || article.generationStatus === "generating") return;

        let brand = null;
        try { brand = await getBrandProfile(); } catch { /* no brand */ }

        startGeneration(article, "geral", brand);
    };

    const togglePanel = (panel: PanelType) => {
        setActivePanel((prev) => (prev === panel ? null : panel));
    };

    // ─── Link insertion handler (opens inline popover) ──────────
    const handleLinkInsert = () => {
        if (!editor) return;
        const previousUrl = editor.getAttributes("link").href || "";
        setLinkModal({ open: true, url: previousUrl || "https://" });
    };

    const applyLink = () => {
        if (!editor) return;
        const url = linkModal.url.trim();
        if (!url || url === "https://") {
            editor.chain().focus().extendMarkRange("link").unsetLink().run();
        } else {
            editor.chain().focus().extendMarkRange("link").setLink({ href: url }).run();
        }
        setLinkModal({ open: false, url: "" });
    };

    const removeLink = () => {
        if (!editor) return;
        editor.chain().focus().extendMarkRange("link").unsetLink().run();
        setLinkModal({ open: false, url: "" });
    };

    // ─── Image insertion handler (opens inline popover) ─────────
    const handleImageInsert = () => {
        if (!editor) return;
        setImageTab("upload");
        setImageModal({ open: true, url: "https://", alt: "" });
    };

    const applyImage = () => {
        if (!editor) return;
        const url = imageModal.url.trim();
        if (url && url !== "https://") {
            editor.chain().focus().setImage({ src: url, alt: imageModal.alt }).run();
        }
        setImageModal({ open: false, url: "", alt: "" });
    };

    const handleFileUpload = async (file: File) => {
        if (!editor || isUploading) return;
        setIsUploading(true);
        setUploadError(null);
        try {
            const formData = new FormData();
            formData.append("file", file);
            const res = await authFetch("/api/upload", { method: "POST", body: formData });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || "Upload failed");
            editor.chain().focus().setImage({ src: data.url, alt: imageModal.alt || file.name }).run();
            setImageModal({ open: false, url: "", alt: "" });
        } catch (err: unknown) {
            setUploadError(err instanceof Error ? err.message : "Erro no upload. Tente novamente.");
        } finally {
            setIsUploading(false);
        }
    };

    const handleExportDoc = () => {
        if (!editor || !article) return;
        const html = articleHtml(editor);

        const header = "<html xmlns:o='urn:schemas-microsoft-com:office:office' xmlns:w='urn:schemas-microsoft-com:office:word' xmlns='http://www.w3.org/TR/REC-html40'><head><meta charset='utf-8'><title>" + article.title + "</title></head><body>";
        const footer = "</body></html>";
        const sourceHTML = header + html + footer;

        const source = 'data:application/vnd.ms-word;charset=utf-8,' + encodeURIComponent(sourceHTML);
        const fileDownload = document.createElement("a");
        document.body.appendChild(fileDownload);
        fileDownload.href = source;
        fileDownload.download = `${slugify(article.title) || 'documento'}.doc`;
        fileDownload.click();
        document.body.removeChild(fileDownload);
    };

    const tabs = [
        { id: "content" as const, icon: FileText, label: "Conteúdo" },
        { id: "outline" as const, icon: List, label: "Sumário" },
        { id: "serp" as const, icon: BarChart3, label: "Fontes" },
        { id: "serpKnowledge" as const, icon: Settings2, label: "Pauta" },
        { id: "brand" as const, icon: Sparkles, label: "Marca" },
    ];

    return (
        <div className="flex flex-col h-screen" style={{ background: 'var(--bg-deep)' }}>
            {/* ─── Top Navigation Bar ─── */}
            <header className="flex flex-wrap items-center justify-between gap-2 px-2 md:px-4 py-2 border-b shrink-0 relative" style={{ borderColor: 'var(--border-default)', background: 'var(--bg-elevated)' }}>
                <button
                    onClick={() => router.push("/planner")}
                    aria-label="Voltar aos artigos"
                    className="flex h-10 w-10 items-center justify-center rounded-lg"
                    style={{ color: 'var(--text-muted)' }}
                >
                    <ArrowLeft className="w-4 h-4" />
                </button>

                {/* ─── WYSIWYG Toolbar (WordPress-grade) ─── */}
                <div data-qa-rolagem="ok" role="toolbar" aria-label="Formatação" className="order-last flex w-full items-center gap-0.5 overflow-x-auto xl:order-none xl:w-auto xl:flex-1 xl:flex-wrap xl:justify-center xl:overflow-visible">
                    {/* Undo / Redo */}
                    <ToolbarBtn icon={Undo2} label="Desfazer (Ctrl+Z)" onClick={() => editor?.chain().focus().undo().run()} disabled={!editor} />
                    <ToolbarBtn icon={Redo2} label="Refazer (Ctrl+Y)" onClick={() => editor?.chain().focus().redo().run()} disabled={!editor} />
                    <ToolbarDivider />

                    {/* Text Formatting */}
                    <ToolbarBtn icon={Bold} label="Negrito" active={editor?.isActive("bold")} onClick={() => editor?.chain().focus().toggleBold().run()} disabled={!editor} />
                    <ToolbarBtn icon={Italic} label="Itálico" active={editor?.isActive("italic")} onClick={() => editor?.chain().focus().toggleItalic().run()} disabled={!editor} />
                    <ToolbarBtn icon={UnderlineIcon} label="Sublinhado" active={editor?.isActive("underline")} onClick={() => editor?.chain().focus().toggleUnderline().run()} disabled={!editor} />
                    <ToolbarBtn icon={Strikethrough} label="Riscado" active={editor?.isActive("strike")} onClick={() => editor?.chain().focus().toggleStrike().run()} disabled={!editor} />
                    <ToolbarDivider />

                    {/* Headings */}
                    <ToolbarBtn icon={Heading2} label="Título 2" active={editor?.isActive("heading", { level: 2 })} onClick={() => editor?.chain().focus().toggleHeading({ level: 2 }).run()} disabled={!editor} />
                    <ToolbarBtn icon={Heading3} label="Título 3" active={editor?.isActive("heading", { level: 3 })} onClick={() => editor?.chain().focus().toggleHeading({ level: 3 }).run()} disabled={!editor} />
                    <ToolbarBtn icon={Heading4} label="Título 4" active={editor?.isActive("heading", { level: 4 })} onClick={() => editor?.chain().focus().toggleHeading({ level: 4 }).run()} disabled={!editor} />
                    <ToolbarDivider />

                    {/* Lists & Blocks */}
                    <ToolbarBtn icon={ListOrdered} label="Lista ordenada" active={editor?.isActive("orderedList")} onClick={() => editor?.chain().focus().toggleOrderedList().run()} disabled={!editor} />
                    <ToolbarBtn icon={ListIcon} label="Lista com marcadores" active={editor?.isActive("bulletList")} onClick={() => editor?.chain().focus().toggleBulletList().run()} disabled={!editor} />
                    <ToolbarBtn icon={Quote} label="Citação" active={editor?.isActive("blockquote")} onClick={() => editor?.chain().focus().toggleBlockquote().run()} disabled={!editor} />
                    <ToolbarBtn icon={Code} label="Bloco de código" active={editor?.isActive("codeBlock")} onClick={() => editor?.chain().focus().toggleCodeBlock().run()} disabled={!editor} />
                    <ToolbarBtn icon={Minus} label="Linha horizontal" onClick={() => editor?.chain().focus().setHorizontalRule().run()} disabled={!editor} />
                    <ToolbarDivider />

                    {/* Text Alignment */}
                    <ToolbarBtn icon={AlignLeft} label="Alinhar esquerda" active={editor?.isActive({ textAlign: "left" })} onClick={() => editor?.chain().focus().setTextAlign("left").run()} disabled={!editor} />
                    <ToolbarBtn icon={AlignCenter} label="Centralizar" active={editor?.isActive({ textAlign: "center" })} onClick={() => editor?.chain().focus().setTextAlign("center").run()} disabled={!editor} />
                    <ToolbarBtn icon={AlignRight} label="Alinhar direita" active={editor?.isActive({ textAlign: "right" })} onClick={() => editor?.chain().focus().setTextAlign("right").run()} disabled={!editor} />
                    <ToolbarDivider />

                    {/* Insert */}
                    <ToolbarBtn icon={Link2} label="Inserir link" active={editor?.isActive("link")} onClick={handleLinkInsert} disabled={!editor} />
                    <ToolbarBtn icon={ImageIcon} label="Inserir imagem" onClick={handleImageInsert} disabled={!editor} />
                </div>

                {/* ─── Link Inline Popover ─── */}
                {linkModal.open && (
                    <div className="absolute top-full right-0 mt-1 z-50 animate-in fade-in slide-in-from-top-2 duration-200">
                        <div className="rounded-xl shadow-2xl border p-3 w-80" style={{ background: 'var(--bg-elevated)', borderColor: 'var(--border-default)' }}>
                            <label className="b2b-label">URL do link</label>
                            <input
                                ref={linkInputRef}
                                type="url"
                                value={linkModal.url}
                                onChange={(e) => setLinkModal(prev => ({ ...prev, url: e.target.value }))}
                                onKeyDown={(e) => { if (e.key === 'Enter') applyLink(); if (e.key === 'Escape') setLinkModal({ open: false, url: '' }); }}
                                className="b2b-input mb-2"
                                placeholder="https://exemplo.com"
                            />
                            <div className="flex items-center gap-2">
                                <button onClick={applyLink} className="b2b-button-primary px-3 py-1.5 text-xs flex-1">
                                    <Check className="w-3 h-3 inline mr-1" /> Aplicar
                                </button>
                                {editor?.isActive('link') && (
                                    <button onClick={removeLink} className="px-3 py-1.5 text-xs rounded-lg border transition-colors" style={{ borderColor: 'var(--border-default)', color: 'var(--text-muted)' }}>
                                        Remover
                                    </button>
                                )}
                                <button onClick={() => setLinkModal({ open: false, url: '' })} className="p-1.5 rounded-lg transition-colors" style={{ color: 'var(--text-muted)' }}>
                                    <X className="w-3.5 h-3.5" />
                                </button>
                            </div>
                        </div>
                    </div>
                )}

                {/* ─── Image Upload/URL Popover ─── */}
                {imageModal.open && (
                    <div className="absolute top-full right-0 mt-1 z-50 animate-in fade-in slide-in-from-top-2 duration-200">
                        <div className="rounded-xl shadow-2xl border p-4 w-96" style={{ background: 'var(--bg-elevated)', borderColor: 'var(--border-default)' }}>
                            {/* Tab switcher */}
                            <div className="flex items-center gap-1 mb-3 p-1 rounded-lg" style={{ background: 'var(--bg-surface)' }}>
                                <button
                                    onClick={() => setImageTab("upload")}
                                    className="flex-1 flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all"
                                    style={{
                                        background: imageTab === "upload" ? 'var(--bg-elevated)' : 'transparent',
                                        color: imageTab === "upload" ? 'var(--brand-primary)' : 'var(--text-muted)',
                                        boxShadow: imageTab === "upload" ? '0 1px 3px rgba(0,0,0,0.15)' : 'none',
                                    }}
                                >
                                    <Upload className="w-3 h-3" /> Upload
                                </button>
                                <button
                                    onClick={() => setImageTab("url")}
                                    className="flex-1 flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all"
                                    style={{
                                        background: imageTab === "url" ? 'var(--bg-elevated)' : 'transparent',
                                        color: imageTab === "url" ? 'var(--brand-primary)' : 'var(--text-muted)',
                                        boxShadow: imageTab === "url" ? '0 1px 3px rgba(0,0,0,0.15)' : 'none',
                                    }}
                                >
                                    <Link2 className="w-3 h-3" /> URL
                                </button>
                            </div>

                            {imageTab === "upload" ? (
                                <>
                                    {/* Upload error banner */}
                                    {uploadError && (
                                        <div className="rounded-lg px-3 py-2 text-xs mb-2" style={{ background: 'rgba(239,68,68,0.1)', color: '#f87171', border: '1px solid rgba(239,68,68,0.2)' }}>
                                            {uploadError}
                                        </div>
                                    )}
                                    {/* Drag-and-drop zone */}
                                    <div
                                        className="rounded-lg border-2 border-dashed p-6 text-center cursor-pointer transition-colors"
                                        style={{ borderColor: 'var(--border-default)' }}
                                        onClick={() => fileInputRef.current?.click()}
                                        onDragOver={(e) => { e.preventDefault(); e.currentTarget.style.borderColor = 'var(--brand-primary)'; }}
                                        onDragLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border-default)'; }}
                                        onDrop={(e) => {
                                            e.preventDefault();
                                            e.currentTarget.style.borderColor = 'var(--border-default)';
                                            const file = e.dataTransfer.files[0];
                                            if (file) handleFileUpload(file);
                                        }}
                                    >
                                        {isUploading ? (
                                            <div className="flex flex-col items-center gap-2">
                                                <Loader2 className="w-6 h-6 animate-spin" style={{ color: 'var(--brand-primary)' }} />
                                                <span className="text-xs" style={{ color: 'var(--text-muted)' }}>Enviando imagem...</span>
                                            </div>
                                        ) : (
                                            <div className="flex flex-col items-center gap-2">
                                                <Upload className="w-6 h-6" style={{ color: 'var(--text-muted)' }} />
                                                <span className="text-xs font-medium" style={{ color: 'var(--text-primary)' }}>Clique ou arraste uma imagem</span>
                                                <span className="text-xs" style={{ color: 'var(--text-muted)' }}>JPEG, PNG, WebP ou GIF (até 5 MB)</span>
                                            </div>
                                        )}
                                    </div>
                                    <input
                                        ref={fileInputRef}
                                        type="file"
                                        accept="image/jpeg,image/png,image/webp,image/gif"
                                        className="hidden"
                                        onChange={(e) => {
                                            const file = e.target.files?.[0];
                                            if (file) handleFileUpload(file);
                                            e.target.value = "";
                                        }}
                                    />
                                </>
                            ) : (
                                <>
                                    <label className="b2b-label">URL da imagem</label>
                                    <input
                                        ref={imageInputRef}
                                        type="url"
                                        value={imageModal.url}
                                        onChange={(e) => setImageModal(prev => ({ ...prev, url: e.target.value }))}
                                        onKeyDown={(e) => { if (e.key === 'Enter') applyImage(); if (e.key === 'Escape') setImageModal({ open: false, url: '', alt: '' }); }}
                                        className="b2b-input mb-2"
                                        placeholder="https://exemplo.com/imagem.jpg"
                                    />
                                    <label className="b2b-label">Texto alternativo (alt)</label>
                                    <input
                                        type="text"
                                        value={imageModal.alt}
                                        onChange={(e) => setImageModal(prev => ({ ...prev, alt: e.target.value }))}
                                        onKeyDown={(e) => { if (e.key === 'Enter') applyImage(); if (e.key === 'Escape') setImageModal({ open: false, url: '', alt: '' }); }}
                                        className="b2b-input mb-2"
                                        placeholder="Descrição da imagem (SEO)"
                                    />
                                    <button onClick={applyImage} className="b2b-button-primary px-3 py-1.5 text-xs w-full">
                                        <ImageIcon className="w-3 h-3 inline mr-1" /> Inserir imagem
                                    </button>
                                </>
                            )}

                            {/* Close button */}
                            <div className="flex justify-end mt-3">
                                <button onClick={() => setImageModal({ open: false, url: '', alt: '' })} className="text-xs px-2 py-1 rounded-md transition-colors" style={{ color: 'var(--text-muted)' }}>
                                    Cancelar
                                </button>
                            </div>
                        </div>
                    </div>
                )}

                <div className="ml-auto flex items-center gap-2 md:gap-3">
                    {/* Editorial Status Toggle */}
                    {article && (() => {
                        const statusConfig: Record<EditorialStatus, { label: string; className: string }> = {
                            draft: { label: "Rascunho", className: "bg-[var(--bg-muted)] text-[var(--text-secondary)]" },
                            review: { label: "Em revisão", className: "bg-amber-500/10 text-amber-400" },
                            published: { label: "Publicado", className: "bg-emerald-500/10 text-emerald-400" },
                        };
                        const current = article.editorialStatus || "draft";
                        const { label, className } = statusConfig[current];
                        const cycleNext: Record<EditorialStatus, EditorialStatus> = {
                            draft: "review",
                            review: "published",
                            published: "draft",
                        };
                        return (
                            <button
                                onClick={() => updateArticle(id, { editorialStatus: cycleNext[current] })}
                                className={`text-xs font-semibold px-2.5 py-1 rounded-full
                                    transition-opacity hover:opacity-80 cursor-pointer ${className}`}
                                title="Clique para alterar status editorial"
                            >
                                {label}
                            </button>
                        );
                    })()}
                    <button
                        onClick={() => {
                            if (editor) {
                                updateArticle(id, { htmlContent: editorHtml(editor) });
                            }
                        }}
                        className="text-xs flex items-center gap-1 hover:opacity-80 transition-opacity" style={{ color: 'var(--text-muted)' }}
                    >
                        <Check className="w-3.5 h-3.5" /> Salvar
                    </button>
                    <button
                        onClick={handleExportDoc}
                        className="text-xs flex items-center gap-1 hover:opacity-80 transition-opacity" style={{ color: 'var(--text-muted)' }}
                        title="Exportar para o Word"
                    >
                        <Download className="w-3.5 h-3.5" /> Exportar
                    </button>
                    <div className="relative">
                        {/* Main publish button */}
                        <div className="flex items-center">
                            <button
                                onClick={async () => {
                                    if (!editor || !article || isPublishing || publishBlocked) return;
                                    if (publishMode === "future" && !scheduleDate) {
                                        setPublishError("Selecione a data e hora para agendar.");
                                        setTimeout(() => setPublishError(null), 5000);
                                        return;
                                    }
                                    setIsPublishing(true);
                                    setPublishError(null);
                                    setPublishResult(null);
                                    const html = articleHtml(editor);
                                    updateArticle(id, { htmlContent: html });
                                    try {
                                        // Na vez deste artigo: se o lote o está enviando agora, este envio espera e atualiza o mesmo post.
                                        const { result, updated } = await sendInTurn(id, async () => {
                                            const current = getArticleById(id) ?? article;
                                            const result = await publishToWordPress(publishRequest(current, html, publishMode, scheduleDate));
                                            updateArticle(id, publishedPatch(current, result, getArticleById(id)?.metadata));
                                            // A API diz se o post já existia: esta aba pode não saber de um envio feito em outra.
                                            const known = Boolean(current.wpPostId) && result.post_id === current.wpPostId;
                                            return { result, updated: result.updated ?? known };
                                        });
                                        setPublishUpdated(updated);
                                        setPublishResult(result);
                                        clearTimeout(resultTimerRef.current);
                                        resultTimerRef.current = setTimeout(() => setPublishResult(null), 20000);
                                    } catch (err) {
                                        // O post não está mais no ar no site conectado: o botão volta a oferecer a escolha.
                                        if (err instanceof ApiError && err.code === "WP_POST_NOT_LIVE") {
                                            updateArticle(id, { metadata: { ...getArticleById(id)?.metadata, wpStatus: "" } });
                                        }
                                        setPublishError(err instanceof Error ? err.message : "Erro desconhecido");
                                        setTimeout(() => setPublishError(null), 8000);
                                    } finally {
                                        setIsPublishing(false);
                                    }
                                }}
                                disabled={isPublishing || Boolean(publishBlocked)}
                                title={publishBlocked || undefined}
                                aria-describedby={publishBlocked ? "publish-blocked" : undefined}
                                className="flex items-center gap-1.5 px-3 py-1.5 rounded-l-md text-xs font-medium transition-all"
                                style={{
                                    background: publishMode === "future" ? "var(--warning)" : "var(--brand-primary)",
                                    color: "var(--on-brand)",
                                    opacity: isPublishing ? 0.7 : publishBlocked ? 0.5 : 1,
                                    cursor: isPublishing ? "wait" : publishBlocked ? "not-allowed" : "pointer",
                                }}
                            >
                                {isPublishing ? (
                                    <><Loader2 className="w-3 h-3 animate-spin" /> Publicando...</>
                                ) : publishResult ? (
                                    <><Check className="w-3 h-3" /> {publishResult.status === "publish" ? "Publicado" : publishResult.status === "future" ? "Agendado" : "Enviado"}</>
                                ) : publishMode === "draft" ? (
                                    <><FileText className="w-3 h-3" /> Enviar rascunho</>
                                ) : publishMode === "future" ? (
                                    <><Calendar className="w-3 h-3" /> Agendar</>
                                ) : (
                                    <><Send className="w-3 h-3" /> {isLive ? <span className="whitespace-nowrap">Atualizar<span className="hidden sm:inline"> no site</span></span> : "Publicar"}</>
                                )}
                            </button>
                            <button
                                ref={publishMenuButtonRef}
                                onClick={() => setShowPublishMenu(!showPublishMenu)}
                                aria-label="Escolher o modo de publicação"
                                aria-expanded={showPublishMenu}
                                className="flex items-center justify-center px-1.5 py-1.5 rounded-r-md transition-all"
                                style={{
                                    background: publishMode === "future" ? "var(--warning)" : "var(--brand-primary-hover)",
                                    color: "var(--on-brand)",
                                    borderLeft: "1px solid var(--bg-deep)",
                                }}
                            >
                                <ChevronDown className={`w-3 h-3 transition-transform ${showPublishMenu ? "rotate-180" : ""}`} />
                            </button>
                        </div>

                        {/* Publish dropdown menu */}
                        {showPublishMenu && (
                            <div className="absolute right-0 top-full mt-1.5 z-50 rounded-lg shadow-2xl p-1.5 min-w-[220px]"
                                style={{ background: "var(--bg-elevated)", border: "1px solid var(--border-default)", boxShadow: "0 4px 20px rgba(0,0,0,0.35)" }}>
                                <p className="text-xs font-bold uppercase tracking-wider px-2 pt-0.5 pb-1.5" style={{ color: "var(--text-muted)" }}>
                                    Modo de publicação
                                </p>
                                {[
                                    { mode: "draft" as const, icon: FileText, label: "Rascunho", desc: "Fica como rascunho no WordPress", color: "var(--brand-primary)", bg: "var(--bg-surface)" },
                                    { mode: "publish" as const, icon: Send, label: "Publicar agora", desc: "Vai ao ar na hora", color: "var(--brand-primary)", bg: "var(--bg-surface)" },
                                    { mode: "future" as const, icon: Calendar, label: "Agendar", desc: "Escolha data e hora", color: "var(--warning)", bg: "var(--bg-surface)" },
                                ].map(({ mode, icon: MIcon, label, desc, color, bg }) => (
                                    <button key={mode}
                                        onClick={() => { setPublishMode(mode); setPublishResult(null); if (mode !== "future") setShowPublishMenu(false); }}
                                        className="w-full text-left px-2 py-2 rounded-md flex items-center gap-2.5 transition-all mb-0.5"
                                        style={{
                                            background: publishMode === mode ? bg : "transparent",
                                            border: publishMode === mode ? `1px solid ${color}` : "1px solid transparent",
                                        }}>
                                        <div className="w-6 h-6 rounded-md flex items-center justify-center shrink-0"
                                            style={{ background: "var(--bg-elevated)" }}>
                                            <MIcon className="w-3 h-3" style={{ color: publishMode === mode ? color : "var(--text-muted)" }} />
                                        </div>
                                        <div className="flex-1 min-w-0">
                                            <p className="text-xs font-medium" style={{ color: publishMode === mode ? color : "var(--text-primary)" }}>{label}</p>
                                            <p className="text-xs" style={{ color: "var(--text-muted)" }}>{desc}</p>
                                        </div>
                                        {publishMode === mode && <Check className="w-3 h-3 shrink-0" style={{ color }} />}
                                    </button>
                                ))}
                                {publishMode === "future" && (
                                    <div className="mt-0.5 px-1.5 pb-1">
                                        <input
                                            type="datetime-local"
                                            value={scheduleDate}
                                            onChange={(e) => setScheduleDate(e.target.value)}
                                            className="w-full text-xs rounded-md px-2.5 py-1.5"
                                            style={{
                                                background: "var(--bg-surface)",
                                                border: "1px solid var(--border-default)",
                                                color: "var(--text-primary)",
                                                outline: "none",
                                            }}
                                            min={new Date().toISOString().slice(0, 16)}
                                        />
                                        <button
                                            onClick={() => setShowPublishMenu(false)}
                                            className="w-full mt-1.5 py-1.5 rounded-md text-xs font-medium flex items-center justify-center gap-1 transition-all hover:opacity-90"
                                            style={{ background: "var(--warning)", color: "var(--on-brand)" }}>
                                            <Check className="w-3 h-3" /> Confirmar
                                        </button>
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                </div>

                {publishBlocked && (
                    <p id="publish-blocked" className="order-last w-full text-right text-xs" style={{ color: 'var(--text-muted)' }}>
                        {publishBlocked}
                    </p>
                )}

                {/* Aviso de envio ao WordPress */}
                {publishResult && (
                    <div role="status" className="fixed bottom-20 md:bottom-6 left-4 right-4 sm:left-auto sm:max-w-sm z-50 rounded-xl px-5 py-4 text-sm" style={{ background: 'var(--bg-elevated)', border: '1px solid var(--brand-primary)', boxShadow: 'var(--shadow-lg)' }}>
                        <div className="flex items-start gap-3">
                            <Check className="w-5 h-5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                            <div className="flex-1 min-w-0">
                                <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                                    {publishResult.status === "publish" ? "Publicado no WordPress" : publishResult.status === "future" ? "Agendado no WordPress" : publishUpdated ? "Rascunho atualizado no WordPress" : "Rascunho criado no WordPress"}
                                </p>
                                <p style={{ color: 'var(--text-secondary)' }}>Post {publishResult.post_id}.</p>
                                {publishResult.warnings?.map((warning) => (
                                    <p key={warning} className="mt-1" style={{ color: 'var(--warning)' }}>{warning}</p>
                                ))}
                                <div className="flex flex-wrap items-center gap-4 mt-1">
                                    {publishResult.link && (
                                        <a href={publishResult.link} target="_blank" rel="noopener noreferrer" className="ga-touch inline-flex items-center gap-1 underline" style={{ color: 'var(--brand-primary)' }}>
                                            <ExternalLink className="w-3.5 h-3.5" /> Ver post
                                        </a>
                                    )}
                                    <a href={publishResult.edit_link} target="_blank" rel="noopener noreferrer" className="ga-touch inline-flex items-center underline" style={{ color: 'var(--text-secondary)' }}>
                                        Editar no WordPress
                                    </a>
                                </div>
                            </div>
                            <button onClick={() => setPublishResult(null)} aria-label="Fechar aviso" className="flex items-center justify-center" style={{ color: 'var(--text-muted)' }}>
                                <X className="w-4 h-4" />
                            </button>
                        </div>
                    </div>
                )}

                {publishError && (
                    <div role="alert" className="fixed bottom-20 md:bottom-6 left-4 right-4 sm:left-auto sm:max-w-sm z-50 rounded-xl px-5 py-4 text-sm" style={{ background: 'var(--bg-elevated)', border: '1px solid var(--error)', boxShadow: 'var(--shadow-lg)' }}>
                        <div className="flex items-start gap-3">
                            <AlertCircle className="w-5 h-5 shrink-0" style={{ color: 'var(--error)' }} />
                            <div className="flex-1 min-w-0">
                                <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>Não foi possível concluir</p>
                                <p style={{ color: 'var(--text-secondary)' }}>{publishError}</p>
                            </div>
                            <button onClick={() => setPublishError(null)} aria-label="Fechar aviso" className="flex items-center justify-center" style={{ color: 'var(--text-muted)' }}>
                                <X className="w-4 h-4" />
                            </button>
                        </div>
                    </div>
                )}
            </header>

            {/* ─── Content Row ─── */}
            <div className="flex flex-col md:flex-row flex-1 overflow-hidden">

                {/* ─── Main Content Area ─── */}
                <div className="flex-1 min-w-0 flex flex-col overflow-hidden">
                    {/* Tab Bar */}
                    <div data-qa-rolagem="ok" className="flex items-center gap-1 px-2 md:px-4 border-b shrink-0 overflow-x-auto" style={{ borderColor: 'var(--border-default)', background: 'var(--bg-surface)' }}>
                        {tabs.map((tab) => (
                            <button
                                key={tab.id}
                                onClick={() => setActiveTab(tab.id)}
                                className="flex shrink-0 items-center gap-1.5 px-3 md:px-4 py-2.5 text-xs font-semibold rounded-t-lg transition-all border-b-2"
                                style={{
                                    borderColor: activeTab === tab.id ? 'var(--brand-primary)' : 'transparent',
                                    color: activeTab === tab.id ? 'var(--brand-primary)' : 'var(--text-muted)',
                                    background: activeTab === tab.id ? 'var(--bg-elevated)' : 'transparent',
                                }}
                            >
                                <tab.icon className="w-3.5 h-3.5" />
                                {tab.label}
                            </button>
                        ))}
                        <div className="flex-1" />
                        {wordCount > 0 && (
                            <div className="flex items-center gap-2 px-3 py-1 rounded-lg" style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}>
                                <Type className="w-3 h-3" style={{ color: 'var(--text-muted)' }} />
                                <span className="text-xs font-mono font-medium" style={{ color: 'var(--text-secondary)' }}>
                                    {wordCount.toLocaleString("pt-BR")} palavras
                                </span>
                            </div>
                        )}
                    </div>

                    {/* Canvas */}
                    <div tabIndex={activeTab === "content" ? undefined : 0} className="flex-1 overflow-y-auto" style={{ background: 'var(--bg-deep)' }}>
                        {/* activeTab content */}
                        {activeTab === "content" && (
                            <div className="relative h-full">
                                {/* ─── CINEMA LOADING OVERLAY ─── */}
                                {article.generationStatus === "generating" && !hasText(article.htmlContent) ? (
                                    <div className="absolute inset-0 z-20 flex items-center justify-center" style={{ background: 'var(--bg-deep)' }}>
                                        <div className="max-w-md w-full mx-auto animate-fadeIn px-4">
                                            {/* Pulsing brain icon */}
                                            <div className="flex justify-center mb-8">
                                                <div className="relative">
                                                    <div className="w-20 h-20 rounded-2xl border border-emerald-500/30 flex items-center justify-center animate-pulse" style={{ background: 'var(--success-bg)' }}>
                                                        <Sparkles className="w-10 h-10 text-emerald-400" />
                                                    </div>
                                                    <div className="absolute -top-1 -right-1 w-5 h-5 bg-emerald-500 rounded-full animate-ping" />
                                                </div>
                                            </div>

                                            {/* Phase title */}
                                            <h3 className="text-2xl font-semibold text-center mb-3" style={{ color: 'var(--text-primary)' }}>
                                                Escrevendo o artigo
                                            </h3>
                                            <p className="text-base text-center mb-12" style={{ color: 'var(--text-secondary)' }}>
                                                Pesquisa, escrita e revisão, nesta ordem.
                                            </p>

                                            {/* Pipeline phases */}
                                            <div className="space-y-4">
                                                {[
                                                    { phase: "started", label: "Começando", icon: "1" },
                                                    { phase: "researching", label: "Pesquisando o assunto", icon: "2" },
                                                    { phase: "writing", label: "Escrevendo", icon: "3" },
                                                    { phase: "reviewing", label: "Revisando o SEO", icon: "4" },
                                                    { phase: "done", label: "Finalizando", icon: "5" },
                                                ].map((step) => {
                                                    const phases = ["started", "researching", "writing", "reviewing", "done"];
                                                    const currentIdx = phases.indexOf(article.currentPhase || "started");
                                                    const stepIdx = phases.indexOf(step.phase);
                                                    const isActive = stepIdx === currentIdx;
                                                    const isDone = stepIdx < currentIdx;

                                                    return (
                                                        <div
                                                            key={step.phase}
                                                            className={`flex items-center gap-4 px-5 py-4 rounded-2xl transition-all duration-500 ${isActive ? "bg-emerald-500/10 border border-emerald-500/30 shadow-[0_0_30px_rgba(16,185,129,0.15)] scale-[1.03]" :
                                                                isDone ? "opacity-60" :
                                                                    "opacity-30"
                                                                }`}
                                                        >
                                                            <div className={`w-10 h-10 rounded-xl flex items-center justify-center text-sm font-bold transition-all duration-500 ${isActive ? "bg-emerald-500 text-black animate-pulse shadow-[0_0_15px_rgba(16,185,129,0.5)]" :
                                                                isDone ? "bg-emerald-500/30 text-emerald-400" :
                                                                    "text-[var(--text-muted)] border border-[var(--border-subtle)]"
                                                                }`}>
                                                                {isDone ? (
                                                                    <Check className="w-5 h-5" />
                                                                ) : (
                                                                    step.icon
                                                                )}
                                                            </div>
                                                            <span className={`text-base font-medium transition-colors duration-500 ${isActive ? "text-emerald-400" :
                                                                isDone ? "text-[var(--text-muted)]" :
                                                                    "text-[var(--text-muted)]"
                                                                }`}>
                                                                {step.label}
                                                            </span>
                                                            {isActive && (
                                                                <div className="ml-auto flex gap-1.5">
                                                                    <span className="w-2 h-2 rounded-full bg-emerald-400 animate-bounce" style={{ animationDelay: "0ms" }} />
                                                                    <span className="w-2 h-2 rounded-full bg-emerald-400 animate-bounce" style={{ animationDelay: "150ms" }} />
                                                                    <span className="w-2 h-2 rounded-full bg-emerald-400 animate-bounce" style={{ animationDelay: "300ms" }} />
                                                                </div>
                                                            )}
                                                        </div>
                                                    );
                                                })}
                                            </div>
                                        </div>
                                    </div>
                                ) : (
                                    <div className="max-w-3xl mx-auto px-4 md:px-8 py-6 md:py-8 relative z-10">
                                        {/* Featured Image */}
                                        {article.imageUrl ? (
                                            <div className="relative group rounded-xl overflow-hidden mb-6" style={{ border: '1px solid var(--border-default)' }}>
                                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                                <img 
                                                    src={article.imageUrl} 
                                                    alt={article.title} 
                                                    className="w-full h-48 object-cover" 
                                                    onError={(e) => { e.currentTarget.style.display = 'none'; }}
                                                />
                                                <div className="absolute inset-0 bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-3">
                                                    <a href={article.imageUrl} target="_blank" rel="noopener noreferrer" className="text-xs px-3 py-1.5 rounded-lg bg-black/60 text-white hover:bg-black/70 transition">
                                                        <ExternalLink className="w-3 h-3 inline mr-1" /> Ver original
                                                    </a>
                                                </div>
                                            </div>
                                        ) : (
                                            <div
                                                onClick={handleGenerateImage}
                                                className="w-full h-32 rounded-xl border border-dashed flex flex-col items-center justify-center gap-2 mb-6 transition-colors cursor-pointer hover:border-opacity-60 relative overflow-hidden group"
                                                style={{ borderColor: 'var(--border-subtle)' }}
                                            >
                                                {isGeneratingImage ? (
                                                    <>
                                                        <Loader2 className="w-6 h-6 animate-spin" style={{ color: 'var(--brand-primary)' }} />
                                                        <span className="text-xs font-medium" style={{ color: 'var(--brand-primary)' }}>Criando imagem com IA...</span>
                                                        <div className="absolute inset-0 bg-emerald-500/5 animate-pulse" />
                                                    </>
                                                ) : (
                                                    <>
                                                        <ImageIcon className="w-6 h-6 group-hover:scale-110 transition-transform" style={{ color: 'var(--text-muted)' }} />
                                                        <span className="text-xs group-hover:text-emerald-400 transition-colors" style={{ color: 'var(--text-muted)' }}>Gerar imagem com IA</span>
                                                    </>
                                                )}
                                            </div>
                                        )}

                                        {/* Editable Title */}
                                        <textarea
                                            ref={titleRef}
                                            rows={1}
                                            value={editableTitle}
                                            onChange={(e) => setEditableTitle(e.target.value.replace(/\n/g, " "))}
                                            onKeyDown={(e) => {
                                                if (e.key === "Enter") e.preventDefault();
                                            }}
                                            onBlur={() => {
                                                if (editableTitle.trim() && editableTitle !== article.title) {
                                                    updateArticle(id, { title: editableTitle.trim() });
                                                }
                                            }}
                                            aria-label="Título do artigo"
                                            className="w-full resize-none [field-sizing:content] text-2xl md:text-3xl font-bold bg-transparent border-none mb-6"
                                            style={{ color: 'var(--text-primary)' }}
                                            placeholder="Título do artigo…"
                                        />

                                        {/* Tiptap Editor / Fade in */}
                                        {article.generationStatus === "failed" && !hasText(article.htmlContent) ? (
                                            /* ─── Error State ─── */
                                            <div className="text-center py-16">
                                                <AlertCircle className="w-7 h-7 mx-auto mb-4" style={{ color: 'var(--error)' }} />
                                                <h3 className="text-base font-semibold mb-2" style={{ color: 'var(--text-primary)' }}>A geração não terminou</h3>
                                                <p className="text-sm max-w-sm mx-auto mb-4" style={{ color: 'var(--text-muted)' }}>{article.errorMessage || "A conexão com a API foi interrompida."}</p>
                                                <button onClick={handleRegenerate} className="b2b-button-secondary">Gerar de novo</button>
                                            </div>
                                        ) : editor ? (
                                            <>
                                                {/* Notion-style BubbleMenu on text selection */}
                                                <BubbleMenu
                                                    editor={editor}
                                                    className="bubble-menu"
                                                >
                                                    <button
                                                        onClick={() => editor.chain().focus().toggleBold().run()}
                                                        className={`bubble-btn ${editor.isActive('bold') ? 'active' : ''}`}
                                                    >
                                                        <Bold className="w-3.5 h-3.5" />
                                                    </button>
                                                    <button
                                                        onClick={() => editor.chain().focus().toggleItalic().run()}
                                                        className={`bubble-btn ${editor.isActive('italic') ? 'active' : ''}`}
                                                    >
                                                        <Italic className="w-3.5 h-3.5" />
                                                    </button>
                                                    <button
                                                        onClick={() => editor.chain().focus().toggleUnderline().run()}
                                                        className={`bubble-btn ${editor.isActive('underline') ? 'active' : ''}`}
                                                    >
                                                        <UnderlineIcon className="w-3.5 h-3.5" />
                                                    </button>
                                                    <button
                                                        onClick={() => editor.chain().focus().toggleStrike().run()}
                                                        className={`bubble-btn ${editor.isActive('strike') ? 'active' : ''}`}
                                                    >
                                                        <Strikethrough className="w-3.5 h-3.5" />
                                                    </button>
                                                    <div className="bubble-divider" />
                                                    <button
                                                        onClick={() => {
                                                            const url = window.prompt('URL do link:');
                                                            if (url) editor.chain().focus().setLink({ href: url }).run();
                                                        }}
                                                        className={`bubble-btn ${editor.isActive('link') ? 'active' : ''}`}
                                                    >
                                                        <Link2 className="w-3.5 h-3.5" />
                                                    </button>
                                                    <button
                                                        onClick={() => {
                                                            const { from, to } = editor.state.selection;
                                                            const text = editor.state.doc.textBetween(from, to, ' ');
                                                            if (text) {
                                                                setSelectedText(text);
                                                                setActivePanel("askAi");
                                                            }
                                                        }}
                                                        className="bubble-btn font-medium"
                                                        style={{ color: 'var(--brand-primary)', width: 'auto', padding: '0 10px' }}
                                                    >
                                                        <Sparkles className="w-3.5 h-3.5 mr-1.5" />
                                                        Pedir IA
                                                    </button>
                                                </BubbleMenu>
                                                <div className="relative">
                                                    <EditorContent editor={editor} />
                                                </div>
                                            </>
                                        ) : article.htmlContent ? (
                                            /* Fallback while Tiptap initializes */
                                            <article
                                                className="prose-ga"
                                                dangerouslySetInnerHTML={{ __html: article.htmlContent || "" }}
                                            />
                                        ) : (
                                            /* ─── Empty State ─── */
                                            <div className="text-center py-16">
                                                <div className="w-14 h-14 rounded-xl flex items-center justify-center mx-auto mb-4" style={{ background: 'var(--bg-surface)', borderColor: 'var(--border-default)', borderWidth: '1px' }}>
                                                    <FileText className="w-7 h-7" style={{ color: 'var(--text-muted)' }} />
                                                </div>
                                                <h3 className="text-base font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>Sem conteúdo disponível</h3>
                                                <p className="text-sm" style={{ color: 'var(--text-muted)' }}>Este artigo ainda não tem conteúdo HTML.</p>
                                            </div>
                                        )}
                                    </div>
                                )}
                            </div>
                        )}

                        {activeTab === "outline" && (
                            <div className="max-w-3xl mx-auto px-6 py-8">
                                <h2 className="text-lg font-semibold mb-4" style={{ color: 'var(--text-primary)' }}>Sumário do Artigo</h2>
                                {headings.length > 0 ? (
                                    <nav className="space-y-1">
                                        {headings.map((h, i) => (
                                            <button
                                                key={i}
                                                onClick={() => {
                                                    if (editor) {
                                                        setActiveTab("content");
                                                        setTimeout(() => {
                                                            const headingElements = document.querySelectorAll('.ProseMirror h1, .ProseMirror h2, .ProseMirror h3, .ProseMirror h4');
                                                            if (headingElements[i]) {
                                                                headingElements[i].scrollIntoView({ behavior: 'smooth', block: 'center' });
                                                            }
                                                        }, 100);
                                                    }
                                                }}
                                                className="w-full text-left px-3 py-2 rounded-lg text-sm transition-colors flex items-center gap-2 hover:opacity-80"
                                                onMouseEnter={(e) => e.currentTarget.style.background = 'var(--bg-elevated)'}
                                                onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
                                                style={{
                                                    paddingLeft: `${(h.level - 1) * 16 + 12}px`,
                                                    color: 'var(--text-secondary)',
                                                }}
                                            >
                                                <span className="text-xs font-mono shrink-0 w-6" style={{ color: 'var(--text-muted)' }}>H{h.level}</span>
                                                <span className="truncate">{h.text}</span>
                                            </button>
                                        ))}
                                    </nav>
                                ) : (
                                    <p className="text-sm" style={{ color: 'var(--text-muted)' }}>Nenhum subtítulo ainda. Use H2 e H3 no texto.</p>
                                )}
                            </div>
                        )}
                        {activeTab === "serp" && (
                            <div className="max-w-3xl mx-auto px-6 py-8">
                                <div className="flex items-center gap-3 mb-8">
                                    <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                        <BarChart3 className="w-5 h-5" style={{ color: 'var(--brand-primary)' }} />
                                    </div>
                                    <div>
                                        <h3 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Fontes</h3>
                                        <p className="text-xs" style={{ color: 'var(--text-muted)' }}>Fontes pesquisadas durante a geração do artigo.</p>
                                    </div>
                                </div>

                                {article?.researchData?.sources && article.researchData.sources.length > 0 ? (
                                    <div className="space-y-4">
                                        {/* Competitor Cards */}
                                        <div className="grid gap-3">
                                            {article.researchData.sources.map((source, idx) => (
                                                <div key={idx} className="p-4 rounded-xl" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                                    <div className="flex items-start justify-between gap-3 mb-2">
                                                        <div className="flex-1 min-w-0">
                                                            <h4 className="text-sm font-medium truncate" style={{ color: 'var(--text-primary)' }}>
                                                                {source.title || `Fonte ${idx + 1}`}
                                                            </h4>
                                                            {source.url && (
                                                                <a href={source.url} target="_blank" rel="noopener noreferrer" className="text-xs truncate block hover:underline" style={{ color: 'var(--brand-primary)' }}>
                                                                    {source.url}
                                                                </a>
                                                            )}
                                                        </div>
                                                        {source.word_count && (
                                                            <span className="text-xs font-bold px-2 py-1 rounded-full shrink-0" style={{ background: 'var(--bg-elevated)', color: 'var(--text-muted)' }}>
                                                                {source.word_count.toLocaleString("pt-BR")} palavras
                                                            </span>
                                                        )}
                                                    </div>
                                                    {source.snippet && (
                                                        <p className="text-xs leading-relaxed line-clamp-2" style={{ color: 'var(--text-muted)' }}>
                                                            {source.snippet}
                                                        </p>
                                                    )}
                                                </div>
                                            ))}
                                        </div>

                                        {/* Trends */}
                                        {article.researchData.trends && article.researchData.trends.length > 0 && (
                                            <div className="p-4 rounded-xl" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                                <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Tendências</span>
                                                <ul className="mt-2 space-y-1">
                                                    {article.researchData.trends.map((trend: string, idx: number) => (
                                                        <li key={idx} className="text-xs flex items-start gap-2" style={{ color: 'var(--text-secondary)' }}>
                                                            <span style={{ color: 'var(--success)' }}>•</span> {trend}
                                                        </li>
                                                    ))}
                                                </ul>
                                            </div>
                                        )}
                                    </div>
                                ) : (
                                    <div className="py-16 text-center rounded-2xl border border-dashed" style={{ borderColor: 'var(--border-subtle)' }}>
                                        <div className="w-12 h-12 rounded-full flex items-center justify-center mx-auto mb-4" style={{ background: 'var(--bg-elevated)' }}>
                                            <BarChart3 className="w-6 h-6" style={{ color: 'var(--text-muted)' }} />
                                        </div>
                                        <h4 className="text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Nenhuma fonte</h4>
                                        <p className="text-xs max-w-xs mx-auto" style={{ color: 'var(--text-muted)' }}>As fontes aparecem quando a pesquisa de um artigo encontra resultados.</p>
                                    </div>
                                )}
                            </div>
                        )}
                        {activeTab === "brand" && (
                            <div className="max-w-3xl mx-auto px-6 py-8">
                                <div className="flex items-center gap-3 mb-8">
                                    <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                        <Sparkles className="w-5 h-5" style={{ color: 'var(--brand-primary)' }} />
                                    </div>
                                    <div>
                                        <h3 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Marca</h3>
                                        <p className="text-xs" style={{ color: 'var(--text-muted)' }}>Perfil de marca salvo, usado na geração.</p>
                                    </div>
                                </div>

                                {brandProfile ? (
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                        <div className="p-5 rounded-xl space-y-2" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                            <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Nome da marca</span>
                                            <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{brandProfile.brand_name || "Não definido"}</p>
                                        </div>
                                        <div className="p-5 rounded-xl space-y-2" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                            <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Tom de voz</span>
                                            <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{brandProfile.tone_of_voice || "Padrão"}</p>
                                        </div>
                                        <div className="md:col-span-2 p-5 rounded-xl space-y-2" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                            <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Público-alvo</span>
                                            <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{brandProfile.target_audience || "Nenhum público específico definido."}</p>
                                        </div>
                                        {brandProfile.guidelines && (
                                            <div className="md:col-span-2 p-5 rounded-xl space-y-2" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                                <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Diretrizes de estilo</span>
                                                <p className="text-sm leading-relaxed" style={{ color: 'var(--text-secondary)' }}>{brandProfile.guidelines}</p>
                                            </div>
                                        )}
                                    </div>
                                ) : (
                                    <div className="py-20 text-center rounded-2xl border border-dashed" style={{ borderColor: 'var(--border-subtle)' }}>
                                        <div className="w-12 h-12 rounded-full flex items-center justify-center mx-auto mb-4">
                                            <Palette className="w-6 h-6" style={{ color: 'var(--text-muted)' }} />
                                        </div>
                                        <h4 className="text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Sem perfil de marca</h4>
                                        <p className="text-xs mb-6 max-w-xs mx-auto" style={{ color: 'var(--text-muted)' }}>Cadastre a marca para a IA usar o tom, o público e as diretrizes do seu site.</p>
                                        <button
                                            onClick={() => router.push('/knowledge')}
                                            className="text-xs font-semibold px-4 py-2 rounded-lg transition-all"
                                            style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-default)', color: 'var(--text-primary)' }}
                                        >
                                            Configurar agora
                                        </button>
                                    </div>
                                )}
                            </div>
                        )}
                        {activeTab === "serpKnowledge" && (
                            <div className="max-w-3xl mx-auto px-6 py-8">
                                <div className="flex items-center gap-3 mb-8">
                                    <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                        <Sparkles className="w-5 h-5" style={{ color: 'var(--brand-primary)' }} />
                                    </div>
                                    <div>
                                        <h3 className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>Pauta</h3>
                                        <p className="text-xs" style={{ color: 'var(--text-muted)' }}>Resumo da palavra-chave e roteiro usados na escrita.</p>
                                    </div>
                                </div>

                                {(article?.keywordBrief || article?.articleOutline) ? (
                                    <div className="space-y-4">
                                        {/* Keyword Brief */}
                                        {article.keywordBrief && hasBriefData(article.keywordBrief) && (
                                            <div className="p-5 rounded-xl space-y-3" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                                <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Palavra-chave</span>
                                                {typeof article.keywordBrief.focus_keyword === "string" && article.keywordBrief.focus_keyword && (
                                                    <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{article.keywordBrief.focus_keyword}</p>
                                                )}
                                                {briefTerms(article.keywordBrief).length > 0 && (
                                                    <ul aria-label="Termos para usar no texto" className="flex flex-wrap gap-1.5">
                                                        {briefTerms(article.keywordBrief).map((term) => (
                                                            <li key={term} className="text-xs px-2 py-1 rounded-md" style={{ background: 'var(--bg-elevated)', color: 'var(--text-secondary)' }}>{term}</li>
                                                        ))}
                                                    </ul>
                                                )}
                                                <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-2 empty:hidden">
                                                    {briefNumbers(article.keywordBrief).map(([key, value]) => (
                                                        <div key={key} className="p-3 rounded-lg text-center" style={{ background: 'var(--bg-elevated)' }}>
                                                            <span className="text-xs uppercase tracking-wide block mb-1" style={{ color: 'var(--text-muted)' }}>
                                                                {key.replace(/_/g, ' ')}
                                                            </span>
                                                            <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>
                                                                {typeof value === 'number' ? value.toLocaleString("pt-BR") : String(value)}
                                                            </span>
                                                        </div>
                                                    ))}
                                                </div>
                                                {Array.isArray(article.keywordBrief.gaps) && (
                                                    <div className="mt-3">
                                                        <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Lacunas</span>
                                                        <ul className="mt-2 space-y-1">
                                                            {(article.keywordBrief.gaps as string[]).map((gap, idx) => (
                                                                <li key={idx} className="text-xs flex items-start gap-2" style={{ color: 'var(--text-secondary)' }}>
                                                                    <span style={{ color: 'var(--warning)' }}>•</span> {gap}
                                                                </li>
                                                            ))}
                                                        </ul>
                                                    </div>
                                                )}
                                            </div>
                                        )}

                                        {/* Article Outline */}
                                        {article.articleOutline?.sections && (
                                            <div className="p-5 rounded-xl space-y-3" style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-default)' }}>
                                                <span className="text-xs font-bold uppercase tracking-widest" style={{ color: 'var(--text-muted)' }}>Roteiro</span>
                                                {article.articleOutline.title_suggestion && (
                                                    <p className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>
                                                        Título sugerido: <strong>{article.articleOutline.title_suggestion}</strong>
                                                    </p>
                                                )}
                                                <div className="space-y-2 mt-2">
                                                    {article.articleOutline.sections.map((section, idx) => (
                                                        <div key={idx} className="flex items-start gap-3 p-3 rounded-lg" style={{ background: 'var(--bg-elevated)' }}>
                                                            <span className="text-xs font-bold rounded-full w-6 h-6 flex items-center justify-center shrink-0" style={{ background: 'var(--brand-primary)', color: 'var(--on-brand)' }}>
                                                                {idx + 1}
                                                            </span>
                                                            <div>
                                                                <span className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{section.heading || (section.type === "intro" ? "Introdução" : section.type === "conclusion" ? "Conclusão" : "Sem título")}</span>
                                                                {section.summary && (
                                                                    <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>{section.summary}</p>
                                                                )}
                                                            </div>
                                                        </div>
                                                    ))}
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                ) : (
                                    <div className="py-16 text-center rounded-2xl border border-dashed" style={{ borderColor: 'var(--border-subtle)' }}>
                                        <div className="w-12 h-12 rounded-full flex items-center justify-center mx-auto mb-4" style={{ background: 'var(--bg-elevated)' }}>
                                            <Sparkles className="w-6 h-6" style={{ color: 'var(--text-muted)' }} />
                                        </div>
                                        <h4 className="text-sm font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>Sem pauta</h4>
                                        <p className="text-xs max-w-xs mx-auto" style={{ color: 'var(--text-muted)' }}>A pauta aparece depois de gerar o artigo.</p>
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                </div>

                {/* ─── Floating Widget Strip ─── */}
                <div className="order-last flex shrink-0 items-center justify-around gap-1.5 border-t py-1 md:w-14 md:flex-col md:justify-start md:border-l md:border-t-0 md:py-4" style={{ borderColor: 'var(--border-default)', background: 'var(--bg-surface)' }}>
                    <FloatingWidgetBtn
                        icon={MessageSquare}
                        active={activePanel === "askAi"}
                        onClick={() => togglePanel("askAi")}
                        label="Assistente"
                    />
                    <FloatingWidgetBtn
                        icon={BarChart3}
                        active={activePanel === "seoScore"}
                        onClick={() => togglePanel("seoScore")}
                        label="Pontuação SEO"
                    />
                    <FloatingWidgetBtn
                        icon={List}
                        active={activePanel === "outline"}
                        onClick={() => togglePanel("outline")}
                        label="Sumário"
                    />
                    <FloatingWidgetBtn
                        icon={Settings2}
                        active={activePanel === "settings"}
                        onClick={() => togglePanel("settings")}
                        label="Config. SEO"
                    />
                </div>

                {/* ─── Slide-in Panel ─── */}
                <div
                    className={`overflow-hidden md:border-l md:transition-all md:duration-300 ${activePanel ? "fixed inset-x-0 top-0 bottom-12 z-40 md:static md:w-80 md:shrink-0" : "hidden md:block md:w-0"}`}
                    style={{ borderColor: 'var(--border-default)', background: 'var(--bg-elevated)' }}
                >
                    {activePanel === "askAi" && <AskAiPanel onClose={() => setActivePanel(null)} editor={editor} selectedText={selectedText} articleTitle={editableTitle} />}
                    {activePanel === "seoScore" && (
                        <SeoScorePanel onClose={() => setActivePanel(null)} analysis={seoAnalysis} keyword={article.keyword} />
                    )}
                    {activePanel === "settings" && (
                        <SeoSettingsPanel onClose={() => setActivePanel(null)} article={article} onRegenerate={handleRegenerate} updateArticle={updateArticle} />
                    )}
                    {activePanel === "outline" && (
                        <OutlinePanel onClose={() => setActivePanel(null)} headings={headings} />
                    )}
                </div>
            </div>
        </div >
    );
}
