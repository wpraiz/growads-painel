/**
 * Endereços lidos do ambiente.
 */

/** API (FastAPI) vista pelo servidor do painel, sem barra no fim. 4632 é a porta local. */
export const BACKEND_URL =
    process.env.BACKEND_URL ||
    process.env.NEXT_PUBLIC_BACKEND_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://127.0.0.1:4632";

/**
 * Caminho usado pelo navegador para chamar a API. Sem `NEXT_PUBLIC_API_URL` o
 * pedido é relativo e passa pelo repasse do Next (next.config.ts); com ela,
 * vai direto (necessário para acompanhar a geração em tempo real em produção).
 */
export function apiUrl(path: string): string {
    const base = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/+$/, "").replace(/\/api\/v1$/, "");
    return `${base}${path}`;
}

export const PRODUCT_NAME = "GrowAds Painel";
export const WP_PLUGIN_URL = "https://wordpress.org/plugins/wpraiz-content-api-tool/";
