"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Menu, X } from "lucide-react";
import { Brand } from "@/components/Brand";
import { CommandPalette } from "@/components/CommandPalette";
import { Sidebar } from "@/components/Sidebar";
import { Loading, Notice } from "@/components/states";
import { isWithin } from "@/components/navigation";
import { useAuth } from "@/lib/AuthContext";

/** Telas sem o menu lateral: cuidam da própria rolagem. */
const FULL_SCREEN_ROUTES = ["/editor", "/login", "/planner/new"];
const PUBLIC_ROUTES = ["/login"];

function Centered({ children }: { children: React.ReactNode }) {
    return <main className="flex min-h-screen flex-col items-center justify-center gap-6 p-4">{children}</main>;
}

export function LayoutShell({ children }: { children: React.ReactNode }) {
    const pathname = usePathname();
    const router = useRouter();
    const { status, retry } = useAuth();
    const [menuPath, setMenuPath] = useState<string | null>(null);
    // o menu do celular fecha sozinho quando a rota muda
    const menuOpen = menuPath === pathname;

    const isPublic = PUBLIC_ROUTES.some((route) => isWithin(pathname, route));
    const isFullScreen = pathname === "/" || FULL_SCREEN_ROUTES.some((route) => isWithin(pathname, route));
    const signedOut = status === "anonymous" || status === "setup";

    useEffect(() => {
        if (signedOut && !isPublic) router.replace("/login");
    }, [signedOut, isPublic, router]);

    if (status === "offline") {
        return (
            <Centered>
                <Brand size="lg" />
                <div className="w-full max-w-md">
                    <Notice
                        title="A API do painel não respondeu"
                        action={
                            <button type="button" onClick={retry} className="b2b-button-primary">
                                Tentar de novo
                            </button>
                        }
                    >
                        Confira se a API está ligada neste computador (porta 4632, no uso local) e tente de novo.
                    </Notice>
                </div>
            </Centered>
        );
    }

    if (status === "loading" || (signedOut && !isPublic)) {
        return (
            <Centered>
                <Loading label="Abrindo o painel" />
            </Centered>
        );
    }

    if (isFullScreen) {
        return (
            <>
                {!isPublic && <CommandPalette />}
                {children}
            </>
        );
    }

    return (
        <div className="flex h-screen overflow-hidden">
            <a href="#main-content" className="skip-to-content">Pular para o conteúdo</a>
            <CommandPalette />
            <Sidebar className="hidden w-56 shrink-0 md:flex" />

            <div
                className="fixed left-0 right-0 top-0 z-40 flex h-14 items-center gap-2 px-3 md:hidden"
                style={{ background: "var(--bg-surface)", borderBottom: "1px solid var(--border-default)" }}
            >
                <button
                    type="button"
                    onClick={() => setMenuPath(pathname)}
                    className="flex h-10 w-10 items-center justify-center rounded-md"
                    style={{ color: "var(--text-primary)" }}
                    aria-label="Abrir menu"
                    aria-expanded={menuOpen}
                >
                    <Menu className="h-5 w-5" />
                </button>
                <Brand />
            </div>

            {menuOpen && (
                <>
                    <div
                        className="fixed inset-0 z-50 bg-black/60 md:hidden"
                        onClick={() => setMenuPath(null)}
                        aria-hidden="true"
                    />
                    <div
                        className="fixed inset-y-0 left-0 z-50 w-64 md:hidden"
                        role="dialog"
                        aria-modal="true"
                        aria-label="Menu de navegação"
                        onKeyDown={(e) => e.key === "Escape" && setMenuPath(null)}
                    >
                        <button
                            type="button"
                            onClick={() => setMenuPath(null)}
                            className="absolute right-2 top-3 z-10 flex h-10 w-10 items-center justify-center rounded-md"
                            style={{ color: "var(--text-muted)" }}
                            aria-label="Fechar menu"
                            autoFocus
                        >
                            <X className="h-4 w-4" />
                        </button>
                        <Sidebar className="w-full" />
                    </div>
                </>
            )}

            <main className="flex-1 overflow-y-auto pt-14 md:pt-0" id="main-content">
                {children}
            </main>
        </div>
    );
}
