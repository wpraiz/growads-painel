/** Diagnóstico do site conectado: chamadas à API e o formato da rodada. */

import { authFetch } from "@/lib/auth-fetch";
import { toApiError } from "@/lib/api-error";

export const PILLARS = [
    { id: "security", name: "Security" },
    { id: "ads", name: "Ads" },
    { id: "adsense", name: "AdSense" },
    { id: "adx", name: "AdX" },
] as const;

export type PillarId = (typeof PILLARS)[number]["id"];
export type ItemState = "ok" | "atencao" | "problema" | "nao_verificado" | "manual";

export interface DiagnosticItem {
    id: string;
    pilar: PillarId;
    titulo: string;
    estado: ItemState;
    evidencia: string;
    como_resolver: string;
    fonte_url: string;
}

export type PillarSummary = Record<ItemState, number> & {
    total: number;
    verificaveis: number;
    completo: boolean;
};

export interface DiagnosticRun {
    site_url: string;
    gerado_em: string;
    requisicoes: number;
    itens: DiagnosticItem[];
    resumo: Record<PillarId, PillarSummary>;
}

export interface DiagnosticSite {
    url: string;
    last_run: DiagnosticRun | null;
    /** segundos até poder rodar de novo */
    retry_after: number;
}

export async function getDiagnostics(): Promise<{ sites: DiagnosticSite[]; cooldown_seconds: number }> {
    const res = await authFetch("/api/v1/diagnostics");
    if (!res.ok) throw await toApiError(res, "Não foi possível ler o diagnóstico.");
    return res.json();
}

export async function runDiagnostic(siteUrl: string, authorized: boolean): Promise<DiagnosticRun> {
    const res = await authFetch("/api/v1/diagnostics/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site_url: siteUrl, authorized }),
    });
    if (!res.ok) throw await toApiError(res, "Não foi possível rodar o diagnóstico.");
    return res.json();
}

/** Baixa a última rodada do site em Markdown. */
export async function downloadDiagnostic(siteUrl: string): Promise<void> {
    const res = await authFetch(`/api/v1/diagnostics/export?site_url=${encodeURIComponent(siteUrl)}`);
    if (!res.ok) throw await toApiError(res, "Não foi possível exportar.");
    const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? "diagnostico.md";
    const url = URL.createObjectURL(await res.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
}
