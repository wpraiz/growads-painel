/**
 * Estados das telas: carregando, erro, vazio e o cabeçalho de página.
 */

import type { ReactNode } from "react";

export function Loading({ label = "Carregando" }: { label?: string }) {
    return (
        <div role="status" className="flex min-h-40 flex-col items-center justify-center gap-3 p-8">
            <span
                aria-hidden="true"
                className="h-6 w-6 animate-spin rounded-full border-2"
                style={{ borderColor: "var(--brand-primary)", borderTopColor: "transparent" }}
            />
            <span className="text-sm" style={{ color: "var(--text-muted)" }}>{label}</span>
        </div>
    );
}

export function Notice({
    tone = "error",
    title,
    children,
    action,
}: {
    tone?: "error" | "warning" | "success" | "info";
    title: string;
    children?: ReactNode;
    action?: ReactNode;
}) {
    return (
        <div
            role={tone === "error" ? "alert" : "status"}
            className="rounded-lg p-4"
            style={{ background: `var(--${tone}-bg)`, border: `1px solid var(--${tone})` }}
        >
            <p className="text-sm font-semibold" style={{ color: `var(--${tone})` }}>{title}</p>
            {children && (
                <div className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{children}</div>
            )}
            {action && <div className="mt-3">{action}</div>}
        </div>
    );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
    return (
        <div
            className="rounded-lg px-6 py-10"
            style={{ border: "1px dashed var(--border-strong)", background: "var(--bg-surface)" }}
        >
            <h2 className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>{title}</h2>
            {children && (
                <p className="mt-1.5 max-w-prose text-sm leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                    {children}
                </p>
            )}
            {action && <div className="mt-4 flex flex-wrap gap-2">{action}</div>}
        </div>
    );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
    return (
        <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
            <div>
                <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>{title}</h1>
                {description && (
                    <p className="mt-1 max-w-prose text-sm" style={{ color: "var(--text-muted)" }}>{description}</p>
                )}
            </div>
            {action}
        </header>
    );
}
