/** Endereço de post a partir de um texto: sem acento, minúsculo e com hífens. */
export function slugify(text: string): string {
    return text
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .slice(0, 200)
        .replace(/^-+|-+$/g, "");
}
