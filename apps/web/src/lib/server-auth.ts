/**
 * Quem chama as rotas do próprio painel (/api/chat, /api/upload e afins) é
 * conferido pela API: o token vai para `GET /api/v1/auth/me`, que vale para a
 * entrada local e para o Firebase.
 */

import { NextResponse } from "next/server";
import { BACKEND_URL } from "@/lib/config";

export async function requireUser(request: Request): Promise<{ uid: string } | NextResponse> {
    const authorization = request.headers.get("authorization") ?? "";
    if (!authorization.startsWith("Bearer ")) {
        return NextResponse.json({ error: "Faça login para continuar." }, { status: 401 });
    }
    try {
        const response = await fetch(`${BACKEND_URL}/api/v1/auth/me`, {
            headers: { Authorization: authorization },
            cache: "no-store",
        });
        if (!response.ok) {
            return NextResponse.json({ error: "Sessão encerrada. Entre de novo." }, { status: 401 });
        }
        const user = (await response.json()) as { id: string };
        return { uid: user.id };
    } catch {
        return NextResponse.json({ error: "A API do painel não respondeu." }, { status: 503 });
    }
}

export const AI_KEY = process.env.GOOGLE_GENERATIVE_AI_API_KEY || process.env.GOOGLE_AI_API_KEY || "";

export function aiNotConfigured(): NextResponse {
    return NextResponse.json(
        { error: "A IA deste recurso não está configurada. Defina GOOGLE_GENERATIVE_AI_API_KEY no painel." },
        { status: 503 },
    );
}
