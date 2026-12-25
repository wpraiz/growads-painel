"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

/**
 * Janela sobre a página, com `<dialog>` modal: o Tab não alcança o que está atrás,
 * Esc fecha e o foco volta para o botão que abriu. Montar é abrir.
 * O campo que deve receber o foco leva `data-autofocus`.
 */
export function Modal({ label, onClose, busy = false, className = "", children }: {
    label: string;
    onClose: () => void;
    /** há um envio em andamento: não fecha por Esc nem por clique fora */
    busy?: boolean;
    className?: string;
    children: ReactNode;
}) {
    const ref = useRef<HTMLDialogElement>(null);
    // lido no primeiro render, antes de qualquer coisa dentro da janela ganhar o foco
    const [opener] = useState(() => (typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null)));

    useEffect(() => {
        const dialog = ref.current;
        if (!dialog) return;
        dialog.showModal();
        dialog.querySelector<HTMLElement>("[data-autofocus]")?.focus();
        return () => {
            dialog.close();
            opener?.focus();
        };
    }, [opener]);

    const close = () => { if (!busy) onClose(); };

    return (
        <dialog
            ref={ref}
            aria-label={label}
            onKeyDown={(e) => {
                if (e.key !== "Escape") return;
                e.preventDefault();
                close();
            }}
            onCancel={(e) => { e.preventDefault(); close(); }}
            onClick={(e) => { if (e.target === e.currentTarget) close(); }}
            className={`m-auto w-[calc(100%-2rem)] rounded-xl p-0 shadow-2xl backdrop:bg-black/60 ${className}`}
            style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)", color: "var(--text-primary)" }}
        >
            {children}
        </dialog>
    );
}
