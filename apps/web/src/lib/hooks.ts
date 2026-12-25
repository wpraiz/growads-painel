"use client";

import { useEffect, useSyncExternalStore } from "react";

const noSubscription = () => () => { };

/** `false` no servidor e na hidratação, `true` depois que a página assume no navegador. */
export function useMounted(): boolean {
    return useSyncExternalStore(noSubscription, () => true, () => false);
}

/**
 * Roda uma vez depois da montagem, em uma microtarefa.
 * Para ler o que só existe no navegador (localStorage, hash e parâmetros da URL):
 * o servidor não tem esses dados, então o primeiro desenho não pode depender deles.
 */
export function useAfterMount(run: () => void): void {
    useEffect(() => {
        let cancelled = false;
        queueMicrotask(() => {
            if (!cancelled) run();
        });
        return () => { cancelled = true; };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
}
