/**
 * `fetch` com o token de quem está logado. Toda chamada à API passa por aqui.
 * Com Firebase configurado usa o token do Firebase; senão, o da entrada local.
 */

import { auth as getAuthSync, FIREBASE_AVAILABLE } from "@/lib/firebase";
import { apiUrl } from "@/lib/config";
import { clearSession, readSession, SESSION_EXPIRED_EVENT } from "@/lib/session";

export async function getAuthHeaders(): Promise<Record<string, string>> {
    const firebaseAuth = FIREBASE_AVAILABLE ? getAuthSync() : null;
    if (firebaseAuth?.currentUser) {
        try {
            return { Authorization: `Bearer ${await firebaseAuth.currentUser.getIdToken(false)}` };
        } catch {
            // sem token novo: segue com o guardado
        }
    }
    const session = readSession();
    return session ? { Authorization: `Bearer ${session.token}` } : {};
}

export async function authFetch(url: string, init?: RequestInit): Promise<Response> {
    const headers = new Headers(init?.headers);
    for (const [key, value] of Object.entries(await getAuthHeaders())) {
        headers.set(key, value);
    }

    const target = url.startsWith("/api/v1/") ? apiUrl(url) : url;
    const response = await fetch(target, { ...init, headers });

    // 401 também é a resposta para senha de aplicativo recusada pelo WordPress;
    // só o código NOT_AUTHENTICATED encerra a sessão do painel.
    if (response.status === 401) {
        const body = await response.clone().json().catch(() => null);
        if (body?.detail?.code === "NOT_AUTHENTICATED") {
            clearSession();
            window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
        }
    }

    return response;
}
