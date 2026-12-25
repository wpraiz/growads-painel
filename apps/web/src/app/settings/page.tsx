"use client";

/** Ajustes: a conta que está usando o painel. */

import Link from "next/link";
import { PageHeader } from "@/components/states";
import { useAuth } from "@/lib/AuthContext";

const ROLE: Record<string, string> = { owner: "Dona do painel", member: "Membro" };

export default function SettingsPage() {
    const { user, info, logout } = useAuth();

    return (
        <div className="mx-auto max-w-4xl p-4 md:p-8">
            <PageHeader title="Ajustes" />

            <section aria-labelledby="account-title" className="mb-8 max-w-xl">
                <h2 id="account-title" className="mb-3 text-base font-semibold">Conta</h2>
                <dl className="rounded-lg p-4 text-sm" style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}>
                    {user?.name && (
                        <>
                            <dt style={{ color: "var(--text-muted)" }}>Nome</dt>
                            <dd className="mb-3 break-words">{user.name}</dd>
                        </>
                    )}
                    <dt style={{ color: "var(--text-muted)" }}>E-mail</dt>
                    <dd className="mb-3 break-all">{user?.email}</dd>
                    <dt style={{ color: "var(--text-muted)" }}>Papel</dt>
                    <dd className="mb-3">{ROLE[user?.role ?? ""] ?? user?.role}</dd>
                    <dt style={{ color: "var(--text-muted)" }}>Entrada</dt>
                    <dd>{info?.mode === "firebase" ? "Firebase" : "Conta local, guardada na sua API"}</dd>
                </dl>
                <button type="button" onClick={() => void logout()} className="b2b-button-secondary mt-3">Sair</button>
            </section>

            <section aria-labelledby="links-title" className="max-w-xl">
                <h2 id="links-title" className="mb-2 text-base font-semibold">Onde mais ajustar</h2>
                <ul className="text-sm">
                    <li><Link href="/sites" className="ga-touch inline-flex min-h-6 items-center underline" style={{ color: "var(--brand-primary)" }}>Conexão com o WordPress</Link></li>
                    <li><Link href="/knowledge" className="ga-touch inline-flex min-h-6 items-center underline" style={{ color: "var(--brand-primary)" }}>Marca e tom de voz</Link></li>
                </ul>
            </section>
        </div>
    );
}
