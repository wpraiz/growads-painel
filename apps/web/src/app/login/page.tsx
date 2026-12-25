"use client";

/**
 * Entrada do painel. No primeiro acesso cria a conta dona; depois é só o login.
 * O botão do Google só existe quando a API usa Firebase.
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Brand } from "@/components/Brand";
import { Loading, Notice } from "@/components/states";
import { useAuth } from "@/lib/AuthContext";
import { errorText } from "@/lib/api-error";
import { FIREBASE_AVAILABLE } from "@/lib/firebase";

const label = "mb-1 block text-sm font-medium";

export default function LoginPage() {
    const router = useRouter();
    const { status, info, isAuthenticated, login, loginWithGoogle, setup } = useAuth();
    const [name, setName] = useState("");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [confirm, setConfirm] = useState("");
    const [setupToken, setSetupToken] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (isAuthenticated) router.replace("/dashboard");
    }, [isAuthenticated, router]);

    const firstAccess = status === "setup";
    const firebaseMode = info?.mode === "firebase";
    const minLength = info?.password_min_length ?? 10;

    const run = async (action: () => Promise<void>) => {
        setBusy(true);
        setError("");
        try {
            await action();
        } catch (err) {
            setError(errorText(err, "Não foi possível entrar."));
        } finally {
            setBusy(false);
        }
    };

    const submit = (e: React.FormEvent) => {
        e.preventDefault();
        if (firstAccess && password !== confirm) {
            setError("As duas senhas estão diferentes.");
            return;
        }
        void run(() =>
            firstAccess
                ? setup({
                      email: email.trim(),
                      password,
                      name: name.trim() || undefined,
                      setup_token: setupToken.trim() || undefined,
                  })
                : login(email.trim(), password),
        );
    };

    if (isAuthenticated) {
        return (
            <main className="flex min-h-screen items-center justify-center">
                <Loading label="Abrindo o painel" />
            </main>
        );
    }

    return (
        <main className="flex min-h-screen flex-col items-center justify-center gap-8 p-4">
            <Brand size="lg" />

            <div className="w-full max-w-sm">
                <h1 className="text-xl font-semibold">{firstAccess ? "Crie a conta dona do painel" : "Entrar"}</h1>
                <p className="mt-1 text-sm" style={{ color: "var(--text-muted)" }}>
                    {firstAccess
                        ? "É o primeiro acesso neste painel. Esta conta fica guardada na sua própria API."
                        : "Use o e-mail e a senha da conta deste painel."}
                </p>

                {firebaseMode && !FIREBASE_AVAILABLE ? (
                    <div className="mt-6">
                        <Notice title="Falta configurar o Firebase no painel">
                            A API está em modo firebase e o painel não tem as variáveis NEXT_PUBLIC_FIREBASE. Veja o
                            arquivo .env.example do painel.
                        </Notice>
                    </div>
                ) : (
                    <form onSubmit={submit} className="mt-6 space-y-4">
                        {firstAccess && (
                            <div>
                                <label htmlFor="name" className={label}>Seu nome (opcional)</label>
                                <input id="name" className="b2b-input w-full" autoComplete="name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
                            </div>
                        )}
                        <div>
                            <label htmlFor="email" className={label}>E-mail</label>
                            <input id="email" type="email" required className="b2b-input w-full" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
                        </div>
                        <div>
                            <label htmlFor="password" className={label}>Senha</label>
                            <input
                                id="password"
                                type="password"
                                required
                                minLength={firstAccess ? minLength : undefined}
                                maxLength={128}
                                className="b2b-input w-full"
                                autoComplete={firstAccess ? "new-password" : "current-password"}
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                            />
                            {firstAccess && (
                                <p className="mt-1 text-xs" style={{ color: "var(--text-muted)" }}>
                                    No mínimo {minLength} caracteres.
                                </p>
                            )}
                        </div>
                        {firstAccess && (
                            <div>
                                <label htmlFor="confirm" className={label}>Repita a senha</label>
                                <input id="confirm" type="password" required className="b2b-input w-full" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
                            </div>
                        )}
                        {firstAccess && info?.setup_token_required && (
                            <div>
                                <label htmlFor="setup-token" className={label}>Código de primeiro acesso</label>
                                <input id="setup-token" type="password" required className="b2b-input w-full" autoComplete="off" value={setupToken} onChange={(e) => setSetupToken(e.target.value)} />
                                <p className="mt-1 text-xs" style={{ color: "var(--text-muted)" }}>
                                    É o valor de SETUP_TOKEN definido na API.
                                </p>
                            </div>
                        )}

                        {error && <Notice title={error} />}

                        <button type="submit" disabled={busy} className="b2b-button-primary w-full disabled:opacity-60">
                            {busy ? "Aguarde" : firstAccess ? "Criar conta e entrar" : "Entrar"}
                        </button>
                        {firebaseMode && (
                            <button type="button" disabled={busy} onClick={() => void run(loginWithGoogle)} className="b2b-button-secondary w-full disabled:opacity-60">
                                Entrar com Google
                            </button>
                        )}
                    </form>
                )}
            </div>
        </main>
    );
}
