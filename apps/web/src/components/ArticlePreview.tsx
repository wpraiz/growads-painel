"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import {
    Copy,
    Check,
    FileText,
    BarChart3,
    Link2,
    Upload,
    Loader2,
    ExternalLink,
    AlertCircle,
} from "lucide-react";
import { publishToWordPress, type PublishResponse } from "@/lib/api";

interface ArticlePreviewProps {
    html: string;
    metadata?: {
        word_count?: number;
        seo_score?: number;
        sources_count?: number;
        elapsed_seconds?: number;
    };
}

export default function ArticlePreview({
    html,
    metadata,
}: ArticlePreviewProps) {
    const [copied, setCopied] = useState(false);
    const [publishState, setPublishState] = useState<
        "idle" | "loading" | "success" | "error"
    >("idle");
    const [publishResult, setPublishResult] = useState<PublishResponse | null>(
        null
    );
    const [publishError, setPublishError] = useState("");

    const handleCopy = async () => {
        try {
            await navigator.clipboard.writeText(html);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
        } catch {
            const textarea = document.createElement("textarea");
            textarea.value = html;
            document.body.appendChild(textarea);
            textarea.select();
            document.execCommand("copy");
            document.body.removeChild(textarea);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
        }
    };

    const handlePublish = async () => {
        // Extrair título do HTML (primeiro <h1>)
        const titleMatch = html.match(/<h1[^>]*>(.*?)<\/h1>/i);
        const title = titleMatch
            ? titleMatch[1].replace(/<[^>]*>/g, "").trim()
            : "Artigo";

        setPublishState("loading");
        setPublishError("");
        setPublishResult(null);

        try {
            const result = await publishToWordPress({
                title,
                content: html,
                status: "draft",
            });
            setPublishState("success");
            setPublishResult(result);
        } catch (err) {
            setPublishState("error");
            setPublishError(
                err instanceof Error ? err.message : "Erro ao publicar."
            );
        }
    };

    if (!html) return null;

    return (
        <motion.div
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: "easeOut" }}
            className="glass overflow-hidden"
        >
            {/* Header Bar */}
            <div
                className="flex items-center justify-between px-6 py-4"
                style={{
                    borderBottom: "1px solid rgba(105, 54, 245, 0.15)",
                    background: "rgba(105, 54, 245, 0.04)",
                }}
            >
                <div className="flex items-center gap-3">
                    <FileText
                        className="w-5 h-5"
                        style={{ color: "var(--brand-accent)" }}
                    />
                    <h3 className="text-base font-semibold text-white">
                        Artigo Gerado
                    </h3>
                </div>

                <div className="flex items-center gap-3">
                    {/* Stats */}
                    {metadata && (
                        <div className="hidden sm:flex items-center gap-4 mr-4">
                            {metadata.word_count && (
                                <StatBadge
                                    icon={<FileText className="w-3.5 h-3.5" />}
                                    value={`${metadata.word_count} palavras`}
                                />
                            )}
                            {metadata.seo_score && (
                                <StatBadge
                                    icon={<BarChart3 className="w-3.5 h-3.5" />}
                                    value={`SEO ${metadata.seo_score}/10`}
                                    highlight={metadata.seo_score >= 8}
                                />
                            )}
                            {metadata.sources_count && (
                                <StatBadge
                                    icon={<Link2 className="w-3.5 h-3.5" />}
                                    value={`${metadata.sources_count} fontes`}
                                />
                            )}
                        </div>
                    )}

                    {/* Copy Button */}
                    <button
                        onClick={handleCopy}
                        className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all duration-200"
                        style={{
                            background: copied
                                ? "rgba(34, 197, 94, 0.15)"
                                : "rgba(105, 54, 245, 0.15)",
                            border: `1px solid ${copied
                                    ? "rgba(34, 197, 94, 0.3)"
                                    : "rgba(105, 54, 245, 0.25)"
                                }`,
                            color: copied ? "var(--success)" : "var(--text-secondary)",
                        }}
                    >
                        {copied ? (
                            <>
                                <Check className="w-4 h-4" />
                                Copiado!
                            </>
                        ) : (
                            <>
                                <Copy className="w-4 h-4" />
                                Copiar HTML
                            </>
                        )}
                    </button>

                    {/* Publish Button */}
                    <button
                        onClick={handlePublish}
                        disabled={publishState === "loading"}
                        className="flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all duration-200"
                        style={{
                            background:
                                publishState === "success"
                                    ? "rgba(34, 197, 94, 0.15)"
                                    : publishState === "error"
                                        ? "rgba(239, 68, 68, 0.12)"
                                        : "rgba(105, 54, 245, 0.2)",
                            border: `1px solid ${publishState === "success"
                                    ? "rgba(34, 197, 94, 0.3)"
                                    : publishState === "error"
                                        ? "rgba(239, 68, 68, 0.3)"
                                        : "rgba(105, 54, 245, 0.35)"
                                }`,
                            color:
                                publishState === "success"
                                    ? "var(--success)"
                                    : publishState === "error"
                                        ? "var(--error)"
                                        : "var(--text-primary)",
                        }}
                    >
                        {publishState === "loading" ? (
                            <>
                                <Loader2 className="w-4 h-4 animate-spin" />
                                Publicando...
                            </>
                        ) : publishState === "success" ? (
                            <>
                                <Check className="w-4 h-4" />
                                Publicado!
                            </>
                        ) : (
                            <>
                                <Upload className="w-4 h-4" />
                                Publicar no WP
                            </>
                        )}
                    </button>
                </div>
            </div>

            {/* Publish Result / Error Toast */}
            {publishState === "success" && publishResult && (
                <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    className="px-6 py-3 flex items-center justify-between"
                    style={{
                        background: "rgba(34, 197, 94, 0.08)",
                        borderBottom: "1px solid rgba(34, 197, 94, 0.15)",
                    }}
                >
                    <div className="flex items-center gap-2 text-sm" style={{ color: "var(--success)" }}>
                        <Check className="w-4 h-4" />
                        Draft criado com sucesso! Post #{publishResult.post_id}
                    </div>
                    <a
                        href={publishResult.edit_link}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="flex items-center gap-1.5 text-sm font-medium transition-colors hover:underline"
                        style={{ color: "var(--brand-light)" }}
                    >
                        Editar no WordPress
                        <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                </motion.div>
            )}

            {publishState === "error" && publishError && (
                <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    className="px-6 py-3 flex items-center gap-2 text-sm"
                    style={{
                        background: "rgba(239, 68, 68, 0.08)",
                        borderBottom: "1px solid rgba(239, 68, 68, 0.15)",
                        color: "var(--error)",
                    }}
                >
                    <AlertCircle className="w-4 h-4 flex-shrink-0" />
                    {publishError}
                </motion.div>
            )}

            {/* Article Content — HTML Puro via dangerouslySetInnerHTML */}
            <div
                className="p-8 prose-ga max-w-none"
                dangerouslySetInnerHTML={{ __html: html }}
            />

            {/* Mobile Stats */}
            {metadata && (
                <div
                    className="sm:hidden flex items-center gap-4 px-6 py-4"
                    style={{
                        borderTop: "1px solid rgba(105, 54, 245, 0.15)",
                        background: "rgba(105, 54, 245, 0.04)",
                    }}
                >
                    {metadata.word_count && (
                        <StatBadge
                            icon={<FileText className="w-3.5 h-3.5" />}
                            value={`${metadata.word_count} palavras`}
                        />
                    )}
                    {metadata.seo_score && (
                        <StatBadge
                            icon={<BarChart3 className="w-3.5 h-3.5" />}
                            value={`SEO ${metadata.seo_score}/10`}
                            highlight={metadata.seo_score >= 8}
                        />
                    )}
                </div>
            )}
        </motion.div>
    );
}

function StatBadge({
    icon,
    value,
    highlight,
}: {
    icon: React.ReactNode;
    value: string;
    highlight?: boolean;
}) {
    return (
        <div
            className="flex items-center gap-1.5 text-xs"
            style={{
                color: highlight ? "var(--success)" : "var(--text-muted)",
            }}
        >
            {icon}
            <span>{value}</span>
        </div>
    );
}
