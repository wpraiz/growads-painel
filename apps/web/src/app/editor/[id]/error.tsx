"use client";

import { useEffect } from "react";
import { AlertTriangle, RotateCcw, ArrowLeft } from "lucide-react";
import Link from "next/link";

export default function EditorError({
    error,
    reset,
}: {
    error: Error & { digest?: string };
    reset: () => void;
}) {
    useEffect(() => {
        console.error("[editor]", error);
    }, [error]);

    return (
        <div className="flex flex-col items-center justify-center h-full px-8" style={{ background: "var(--bg-deep)" }}>
            <div className="max-w-lg text-center space-y-5">
                <div
                    className="w-14 h-14 rounded-2xl flex items-center justify-center mx-auto"
                    style={{ background: "var(--error-bg)", border: "1px solid var(--error)" }}
                >
                    <AlertTriangle className="w-6 h-6" style={{ color: "var(--error)" }} />
                </div>

                <div>
                    <h1 className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
                        Erro no Editor
                    </h1>
                    <p className="text-sm mt-2 leading-relaxed" style={{ color: "var(--text-muted)" }}>
                        Um erro interrompeu o editor. As últimas alterações podem não ter sido salvas.
                    </p>
                </div>

                {error.message && (
                    <div
                        className="text-xs text-left p-3 rounded-lg font-mono break-all max-h-24 overflow-auto"
                        style={{
                            background: "var(--bg-surface)",
                            color: "var(--text-muted)",
                            border: "1px solid var(--border-default)",
                        }}
                    >
                        {error.message}
                    </div>
                )}

                <div className="flex items-center justify-center gap-3 pt-1">
                    <button
                        onClick={reset}
                        className="b2b-button-primary px-4 py-2 text-sm flex items-center gap-2"
                    >
                        <RotateCcw className="w-4 h-4" />
                        Tentar de novo
                    </button>
                    <Link
                        href="/planner"
                        className="px-4 py-2 text-sm flex items-center gap-2 rounded-lg transition-colors"
                        style={{
                            background: "var(--bg-surface)",
                            color: "var(--text-secondary)",
                            border: "1px solid var(--border-default)",
                        }}
                    >
                        <ArrowLeft className="w-4 h-4" />
                        Voltar aos artigos
                    </Link>
                </div>
            </div>
        </div>
    );
}
