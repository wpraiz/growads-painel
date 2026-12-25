/**
 * Salvamento do texto enquanto se digita: no máximo um pedido por artigo a cada
 * intervalo, sempre com a versão mais nova. Um pedido por tecla passaria do
 * limite geral da API.
 */
export function createAutosave(send: (id: string, html: string, init?: RequestInit) => void, everyMs = 1000) {
    const slots = new Map<string, { sentAt: number; html?: string; timer?: ReturnType<typeof setTimeout> }>();

    const fire = (id: string, init?: RequestInit) => {
        const slot = slots.get(id);
        if (!slot) return;
        clearTimeout(slot.timer);
        slot.timer = undefined;
        const { html } = slot;
        if (html === undefined) return;
        slot.html = undefined;
        slot.sentAt = Date.now();
        send(id, html, init);
    };

    return {
        push(id: string, html: string) {
            const slot = slots.get(id) ?? { sentAt: 0 };
            slots.set(id, slot);
            slot.html = html;
            const wait = slot.sentAt + everyMs - Date.now();
            if (wait <= 0) fire(id);
            else slot.timer ??= setTimeout(() => fire(id), wait);
        },
        /** descarta o que ainda não foi: um texto mais novo vai por outro caminho */
        drop(id: string) {
            const slot = slots.get(id);
            if (!slot) return;
            clearTimeout(slot.timer);
            slot.timer = undefined;
            slot.html = undefined;
        },
        /** manda já o que está esperando (a página vai fechar) */
        flush(init?: RequestInit) {
            for (const id of slots.keys()) fire(id, init);
        },
    };
}
