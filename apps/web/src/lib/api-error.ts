/**
 * Lê o erro da API nos três formatos que ela usa:
 * `{detail: {code, error}}`, `{detail: "texto"}` e a lista de validação do FastAPI.
 */

export class ApiError extends Error {
    constructor(
        message: string,
        readonly status: number,
        readonly code?: string,
    ) {
        super(message);
        this.name = "ApiError";
    }
}

export async function toApiError(response: Response, fallback: string): Promise<ApiError> {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;

    if (detail && typeof detail === "object" && !Array.isArray(detail) && typeof detail.error === "string") {
        return new ApiError(detail.error, response.status, detail.code);
    }
    if (typeof detail === "string") {
        return new ApiError(detail, response.status);
    }
    if (Array.isArray(detail) && detail.length) {
        const first = detail[0] as { loc?: unknown[]; msg?: string };
        const field = String(first.loc?.[first.loc.length - 1] ?? "");
        return new ApiError(`${fallback} Confira o campo ${field || "enviado"}.`, response.status, "VALIDATION");
    }
    return new ApiError(`${fallback} (HTTP ${response.status})`, response.status);
}

/** Texto para a tela a partir de qualquer erro de chamada. */
export function errorText(error: unknown, fallback: string): string {
    if (error instanceof ApiError) return error.message;
    // `fetch` devolve TypeError quando a API não responde.
    if (error instanceof TypeError) return "A API do painel não respondeu. Confira se ela está ligada e tente de novo.";
    return error instanceof Error && error.message ? error.message : fallback;
}
