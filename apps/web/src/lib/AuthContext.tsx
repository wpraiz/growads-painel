"use client";

/**
 * Entrada do painel. O padrão é a conta local guardada pela API
 * (primeiro acesso, login e sair). O Firebase só entra quando a API está em
 * modo firebase e o painel tem as variáveis dele.
 */

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
    ensureFirebase,
    getFirebaseAuth,
    getGoogleProvider,
    signInWithPopup,
    signInWithEmailAndPassword,
    signOut,
    onAuthStateChanged,
    FIREBASE_AVAILABLE,
} from "@/lib/firebase";
import { apiUrl } from "@/lib/config";
import { ApiError, toApiError } from "@/lib/api-error";
import { authFetch } from "@/lib/auth-fetch";
import {
    clearSession,
    readSession,
    writeSession,
    SESSION_EXPIRED_EVENT,
    type Session,
    type SessionUser,
} from "@/lib/session";

export type AuthStatus = "loading" | "offline" | "setup" | "anonymous" | "authenticated";

export interface ApiAuthInfo {
    mode: "local" | "firebase";
    setup_required: boolean;
    setup_token_required: boolean;
    password_min_length: number;
}

export interface SetupData {
    email: string;
    password: string;
    name?: string;
    setup_token?: string;
}

interface AuthContextValue {
    status: AuthStatus;
    info: ApiAuthInfo | null;
    user: SessionUser | null;
    isAuthenticated: boolean;
    loading: boolean;
    profileId: string | null;
    login: (email: string, password: string) => Promise<void>;
    loginWithGoogle: () => Promise<void>;
    setup: (data: SetupData) => Promise<void>;
    logout: () => Promise<void>;
    retry: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth() {
    const context = useContext(AuthContext);
    if (!context) throw new Error("useAuth precisa estar dentro de AuthProvider");
    return context;
}

async function postAuth(path: string, body: unknown): Promise<Session> {
    const response = await fetch(apiUrl(path), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    if (!response.ok) throw await toApiError(response, "Não foi possível entrar.");
    return response.json();
}

async function fetchMe(): Promise<SessionUser | null> {
    const response = await authFetch("/api/v1/auth/me");
    if (response.status === 401) return null;
    if (!response.ok) throw await toApiError(response, "Não foi possível ler a sua conta.");
    return response.json();
}

export function AuthProvider({ children }: { children: ReactNode }) {
    const [status, setStatus] = useState<AuthStatus>("loading");
    const [info, setInfo] = useState<ApiAuthInfo | null>(null);
    const [user, setUser] = useState<SessionUser | null>(null);
    const [attempt, setAttempt] = useState(0);

    const enter = useCallback((next: SessionUser | null) => {
        setUser(next);
        setStatus(next ? "authenticated" : "anonymous");
    }, []);

    useEffect(() => {
        let cancelled = false;
        let unsubscribe: (() => void) | null = null;

        async function start() {
            const response = await fetch(apiUrl("/api/v1/auth/status"));
            if (!response.ok) throw new ApiError("API indisponível", response.status);
            const data = (await response.json()) as ApiAuthInfo;
            if (cancelled) return;
            setInfo(data);

            if (data.mode === "firebase") {
                if (!FIREBASE_AVAILABLE) return enter(null);
                await ensureFirebase();
                const firebaseAuth = await getFirebaseAuth();
                if (!firebaseAuth) return enter(null);
                unsubscribe = await onAuthStateChanged(firebaseAuth, async (firebaseUser) => {
                    const me = firebaseUser ? await fetchMe().catch(() => null) : null;
                    if (!cancelled) enter(me);
                });
                return;
            }

            if (data.setup_required) {
                clearSession();
                setStatus("setup");
                return;
            }
            const me = readSession() ? await fetchMe() : null;
            if (!cancelled) enter(me);
        }

        start().catch(() => {
            if (!cancelled) setStatus("offline");
        });

        const expired = () => enter(null);
        window.addEventListener(SESSION_EXPIRED_EVENT, expired);
        return () => {
            cancelled = true;
            unsubscribe?.();
            window.removeEventListener(SESSION_EXPIRED_EVENT, expired);
        };
    }, [attempt, enter]);

    const retry = useCallback(() => {
        setStatus("loading");
        setAttempt((n) => n + 1);
    }, []);

    const login = useCallback(
        async (email: string, password: string) => {
            if (info?.mode === "firebase") {
                await ensureFirebase();
                const firebaseAuth = await getFirebaseAuth();
                if (!firebaseAuth) throw new Error("O Firebase não está configurado neste painel.");
                await signInWithEmailAndPassword(firebaseAuth, email, password);
                return;
            }
            const session = await postAuth("/api/v1/auth/login", { email, password });
            writeSession(session);
            enter(session.user);
        },
        [info?.mode, enter],
    );

    const loginWithGoogle = useCallback(async () => {
        await ensureFirebase();
        const firebaseAuth = await getFirebaseAuth();
        const provider = await getGoogleProvider();
        if (!firebaseAuth || !provider) throw new Error("O Firebase não está configurado neste painel.");
        await signInWithPopup(firebaseAuth, provider);
    }, []);

    const setup = useCallback(
        async (data: SetupData) => {
            const session = await postAuth("/api/v1/auth/setup", data);
            writeSession(session);
            setInfo((current) => (current ? { ...current, setup_required: false } : current));
            enter(session.user);
        },
        [enter],
    );

    const logout = useCallback(async () => {
        try {
            if (info?.mode === "firebase") {
                const firebaseAuth = await getFirebaseAuth();
                if (firebaseAuth) await signOut(firebaseAuth);
            } else {
                await authFetch("/api/v1/auth/logout", { method: "POST" });
            }
        } catch {
            // sem resposta da API: a sessão sai deste navegador do mesmo jeito
        }
        clearSession();
        enter(null);
    }, [info, enter]);

    return (
        <AuthContext.Provider
            value={{
                status,
                info,
                user,
                isAuthenticated: status === "authenticated",
                loading: status === "loading",
                profileId: user?.id ?? null,
                login,
                loginWithGoogle,
                setup,
                logout,
                retry,
            }}
        >
            {children}
        </AuthContext.Provider>
    );
}
