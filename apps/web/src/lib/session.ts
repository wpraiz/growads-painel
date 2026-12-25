/**
 * Sessão da entrada local: o token que a API devolve no primeiro acesso e no login.
 */

export interface SessionUser {
    id: string;
    email: string;
    name: string;
    role: string;
}

export interface Session {
    token: string;
    /** segundos desde 1970 */
    expires_at: number;
    user: SessionUser;
}

export const SESSION_KEY = "ga_session";
export const SESSION_EXPIRED_EVENT = "ga:session-expired";

export function readSession(): Session | null {
    if (typeof window === "undefined") return null;
    try {
        const session = JSON.parse(localStorage.getItem(SESSION_KEY) || "null") as Session | null;
        if (!session?.token || !session.user?.id) return null;
        if (session.expires_at && session.expires_at * 1000 < Date.now()) return null;
        return session;
    } catch {
        return null;
    }
}

export function writeSession(session: Session): void {
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

export function clearSession(): void {
    localStorage.removeItem(SESSION_KEY);
}
