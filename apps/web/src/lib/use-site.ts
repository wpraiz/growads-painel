"use client";

/** Estado do site WordPress conectado, lido da API. */

import { useCallback, useEffect, useState } from "react";
import { errorText } from "@/lib/api-error";
import { getWPCredentials, type WPCredentialsResponse } from "@/lib/api";

export type SiteState =
    | { state: "loading" }
    | { state: "error"; message: string }
    | { state: "ready"; site: WPCredentialsResponse | null };

export function useSite() {
    const [result, setResult] = useState<SiteState>({ state: "loading" });
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        let cancelled = false;
        getWPCredentials()
            .then((data) => !cancelled && setResult({ state: "ready", site: data.is_configured ? data : null }))
            .catch((error) =>
                !cancelled && setResult({ state: "error", message: errorText(error, "Não foi possível ler o site conectado.") }),
            );
        return () => {
            cancelled = true;
        };
    }, [attempt]);

    const reload = useCallback(() => {
        setResult({ state: "loading" });
        setAttempt((n) => n + 1);
    }, []);

    return { ...result, reload };
}
