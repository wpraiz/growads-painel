"use client";

/** Conecte seu site: WordPress com senha de aplicativo. */

import { useState } from "react";
import { Loading, Notice, PageHeader } from "@/components/states";
import { errorText } from "@/lib/api-error";
import { WP_PLUGIN_URL } from "@/lib/config";
import {
    saveWPCredentials,
    testWPConnection,
    testWPInput,
    type WPCredentialsResponse,
    type WPTestResult,
} from "@/lib/api";
import { useSite } from "@/lib/use-site";

const label = "mb-1 block text-sm font-medium";
const hint = "mt-1 text-xs";

/** "exemplo.com.br" vira "https://exemplo.com.br". */
function withScheme(typed: string): string {
    const clean = typed.trim().replace(/\/+$/, "");
    return clean && !/^[a-z][a-z0-9+.-]*:\/\//i.test(clean) ? `https://${clean}` : clean;
}

function isSiteAddress(address: string): boolean {
    try {
        const { protocol, hostname } = new URL(address);
        return /^https?:$/.test(protocol) && (hostname.includes(".") || hostname === "localhost" || hostname.startsWith("["));
    } catch {
        return false;
    }
}

type Outcome = { ok: true; test: WPTestResult } | { ok: false; message: string };

function Plugin({ test }: { test: WPTestResult }) {
    if (test.plugin_active) {
        return (
            <p>
                Plugin WPRaiz Content API Tool reconhecido{test.plugin_version ? `, versão ${test.plugin_version}` : ""}.
            </p>
        );
    }
    return (
        <p>
            O plugin WPRaiz Content API Tool não foi encontrado. A publicação funciona pela API padrão do WordPress, e
            o plugin é recomendado para levar também os campos de SEO.{" "}
            <a href={test.plugin_url || WP_PLUGIN_URL} target="_blank" rel="noopener noreferrer" className="font-semibold underline" style={{ color: "var(--brand-primary)" }}>
                Instalar o plugin
            </a>
        </p>
    );
}

function ConnectionForm({ saved, onSaved }: { saved: WPCredentialsResponse | null; onSaved: () => void }) {
    const [url, setUrl] = useState(saved?.wp_url ?? "");
    const [user, setUser] = useState(saved?.wp_user ?? "");
    const [password, setPassword] = useState("");
    const [busy, setBusy] = useState<"" | "connect" | "test">("");
    const [outcome, setOutcome] = useState<Outcome | null>(null);

    const cleanUrl = withScheme(url);
    const profileUrl = /^https?:\/\/.+\..+|^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])/.test(cleanUrl)
        ? `${cleanUrl}/wp-admin/profile.php#application-passwords-section`
        : null;
    // em branco: mantém a senha já guardada para o mesmo endereço e usuário
    const keepsPassword = !password && saved !== null && saved.wp_url === cleanUrl && saved.wp_user === user.trim();

    const connect = async (e: React.FormEvent) => {
        e.preventDefault();
        setOutcome(null);
        setUrl(cleanUrl);
        if (!isSiteAddress(cleanUrl)) {
            setOutcome({ ok: false, message: "Endereço inválido. Escreva como no exemplo: https://seusite.com.br" });
            return;
        }
        setBusy("connect");
        try {
            if (!keepsPassword) {
                const creds = { wp_url: cleanUrl, wp_user: user.trim(), wp_app_password: password.trim() };
                // testa antes de guardar, para uma senha errada não apagar a que funciona
                await testWPInput(creds);
                await saveWPCredentials(creds);
            }
            const test = await testWPConnection();
            setOutcome({ ok: true, test });
            setPassword("");
            onSaved();
        } catch (error) {
            setOutcome({ ok: false, message: errorText(error, "Não foi possível conectar o site.") });
        } finally {
            setBusy("");
        }
    };

    return (
        <form onSubmit={connect} className="max-w-xl space-y-4">
            <div>
                <label htmlFor="wp-url" className={label}>Endereço do WordPress</label>
                <input id="wp-url" type="text" inputMode="url" autoCapitalize="none" autoCorrect="off" spellCheck={false} required className="b2b-input w-full" placeholder="https://seusite.com.br" value={url} onChange={(e) => setUrl(e.target.value)} onBlur={() => setUrl(cleanUrl)} />
            </div>
            <div>
                <label htmlFor="wp-user" className={label}>Usuário do WordPress</label>
                <input id="wp-user" required autoComplete="off" className="b2b-input w-full" value={user} onChange={(e) => setUser(e.target.value)} />
            </div>
            <div>
                <label htmlFor="wp-password" className={label}>Senha de aplicativo</label>
                <input
                    id="wp-password"
                    type="password"
                    autoComplete="off"
                    required={!keepsPassword}
                    className="b2b-input w-full"
                    placeholder={keepsPassword ? "Deixe em branco para manter a guardada" : "xxxx xxxx xxxx xxxx xxxx xxxx"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                />
                <p className={hint} style={{ color: "var(--text-muted)" }}>
                    Não é a senha de login. Ela fica cifrada na API e não volta para o navegador.
                </p>
            </div>

            <div aria-live="polite">
                {outcome?.ok && (
                    <Notice tone="success" title="Site conectado">
                        <Plugin test={outcome.test} />
                    </Notice>
                )}
                {outcome && !outcome.ok && <Notice title="O site não foi conectado">{outcome.message}</Notice>}
            </div>

            <button type="submit" disabled={busy !== ""} className="b2b-button-primary disabled:opacity-60">
                {busy === "connect" ? "Testando a conexão" : saved ? "Testar e salvar" : "Conectar site"}
            </button>

            <section aria-labelledby="how-title" className="rounded-lg p-4" style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}>
                <h2 id="how-title" className="text-sm font-semibold">Como gerar a senha de aplicativo</h2>
                <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm" style={{ color: "var(--text-secondary)" }}>
                    <li>No painel do WordPress, abra Usuários e depois Perfil.</li>
                    <li>Vá até Senhas de aplicativo, no fim da página.</li>
                    <li>Escreva o nome GrowAds Painel e clique em Adicionar nova senha de aplicativo.</li>
                    <li>Copie a senha mostrada e cole aqui. O WordPress só a mostra uma vez.</li>
                </ol>
                <p className="mt-2 text-sm" style={{ color: "var(--text-muted)" }}>
                    Use um usuário com permissão para publicar. O WordPress só oferece senha de aplicativo em site com HTTPS
                    ou em ambiente local.
                </p>
                {profileUrl && (
                    <a href={profileUrl} target="_blank" rel="noopener noreferrer" className="ga-touch mt-2 inline-flex items-center text-sm font-semibold underline" style={{ color: "var(--brand-primary)" }}>
                        Abrir o perfil no seu WordPress
                    </a>
                )}
            </section>
        </form>
    );
}

export default function SitesPage() {
    const site = useSite();
    // o formulário continua montado enquanto o estado é relido depois de salvar
    const [saved, setSaved] = useState<WPCredentialsResponse | null | undefined>(undefined);
    const [version, setVersion] = useState(0);
    if (site.state === "ready" && site.site !== saved) setSaved(site.site);

    return (
        <div className="mx-auto max-w-4xl p-4 md:p-8">
            <PageHeader title="Conecte seu site" description="O painel publica no seu WordPress com uma senha de aplicativo, que você pode revogar quando quiser." />

            {site.state === "error" && (
                <Notice
                    title={site.message}
                    action={<button type="button" onClick={() => { site.reload(); setVersion((v) => v + 1); }} className="b2b-button-secondary">Tentar de novo</button>}
                />
            )}
            {site.state === "loading" && saved === undefined && <Loading label="Lendo o site conectado" />}
            {saved && (
                <div className="mb-6 rounded-lg p-4" style={{ background: "var(--bg-surface)", border: "1px solid var(--border-default)" }}>
                    <p className="break-all text-base font-semibold">{saved.wp_url}</p>
                    <p className="text-sm" style={{ color: saved.is_connected ? "var(--success)" : "var(--warning)" }}>
                        {saved.is_connected ? "Conexão testada" : "Guardado, ainda sem teste que passou"}
                    </p>
                </div>
            )}
            {saved !== undefined && <ConnectionForm key={version} saved={saved} onSaved={site.reload} />}
        </div>
    );
}
