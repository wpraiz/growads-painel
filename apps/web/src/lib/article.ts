/** O que o editor, a lista e o envio ao WordPress precisam saber do mesmo jeito. */

import type { Article, PublishResponse, SimplePublishRequest } from "@/lib/api";
import { slugify } from "@/lib/slug";

/** `<p></p>`, que o editor vazio devolve, não é texto. */
export function hasText(html: string | undefined): boolean {
    return (html ?? "").replace(/<[^>]*>/g, "").replace(/&nbsp;/g, " ").trim() !== "";
}

/** A capa que a tela mostra e a que o post já recebeu daqui. */
export function coverFields(article: Article): Pick<SimplePublishRequest, "image_url" | "wp_image_url"> {
    return {
        image_url: article.imageUrl,
        wp_image_url: article.metadata?.wpImage as string | undefined,
    };
}

/** `wpImage` depois do envio: a capa mandada; "nenhuma" em post novo sem ela; senão o que já era. */
export function sentCover(article: Article, result: PublishResponse): string | undefined {
    if (result.wp_image_url) return result.wp_image_url;
    if (result.post_id !== article.wpPostId) return "";
    return article.metadata?.wpImage as string | undefined;
}

/**
 * O post deste artigo ficou no ar no último envio. Vem do que o WordPress respondeu (`wpStatus`),
 * e não do selo editorial, que a pessoa muda à mão.
 */
export function isLiveOnSite(article: Article | undefined): boolean {
    return Boolean(article?.wpPostId) && article?.metadata?.wpStatus === "publish";
}

/** Meta descrição que a geração escreveu, na pauta do artigo. */
export function generatedDescription(article: Article): string {
    return (article.articleOutline?.meta_description ?? "").trim();
}

/** Título, endereço e descrição para buscadores. Vazio = usa o do artigo (ou o da geração). */
export function readSeo(article: Article): { title: string; slug: string; description: string } {
    const seo = (article.metadata?.seo ?? {}) as Partial<Record<"title" | "slug" | "description", string>>;
    return { title: seo.title ?? "", slug: seo.slug ?? "", description: seo.description || generatedDescription(article) };
}

/**
 * O pedido de envio ao WordPress. O editor e o lote montam o mesmo pedido: SEO salvo,
 * capa da tela e o post já criado (com o site dele), para atualizar em vez de criar outro.
 */
export function publishRequest(
    article: Article,
    html: string,
    status: NonNullable<SimplePublishRequest["status"]>,
    scheduledDate?: string,
): SimplePublishRequest {
    const seo = readSeo(article);
    return {
        title: article.title,
        content: html,
        // Post já criado mantém o endereço, a não ser que a pessoa defina outro.
        slug: seo.slug || (article.wpPostId ? "" : slugify(article.title)),
        seo_title: seo.title,
        seo_desc: seo.description,
        wp_post_id: article.wpPostId,
        wp_site: article.metadata?.wpSite as string | undefined,
        // Publicar o que o painel dá como no ar é atualizar aquele post: a API recusa se ele não está mais lá.
        wp_status: article.metadata?.wpStatus as string | undefined,
        // Outra aba pode ter enviado este artigo antes: com o artigo no pedido, a API atualiza o mesmo post.
        article_id: article.id,
        status,
        scheduled_date: status === "future" ? scheduledDate : undefined,
        ...coverFields(article),
    };
}

/**
 * O que gravar no artigo depois do envio. Sem `wpSite` o próximo envio não reconhece
 * o post e cria outro; `wpStatus` é como o WordPress disse que o post ficou.
 * `metadata` é a mais recente do artigo, se a tela tiver uma.
 */
export function publishedPatch(
    article: Article,
    result: PublishResponse,
    metadata: Article["metadata"] = article.metadata,
): Partial<Article> {
    return {
        editorialStatus: result.status === "publish" ? "published" : result.status === "future" ? "review" : "draft",
        ...(result.image_url ? { imageUrl: result.image_url } : {}),
        wpPostId: result.post_id,
        wpLink: result.link || undefined,
        metadata: { ...metadata, wpSite: result.site_url, wpStatus: result.status, wpImage: sentCover(article, result) },
    };
}
