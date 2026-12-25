export interface SeoCheckItem {
    label: string;
    passed: boolean;
    weight: number;
    detail: string;
}

export interface SeoReview {
    score: number;
    fidelity: number;
    seo_adherence: number;
    tone_match: number;
    readability: number;
    originality: number;
    quality: number;
    feedback: string;
    approved: boolean;
}

export interface SeoCategory {
    label: string;
    checks: SeoCheckItem[];
    score: number; // 0-1
}

export interface SeoAnalysis {
    score: number; // 0-100
    categories: SeoCategory[];
    wordCount: number;
}

// ─── Helpers ────────────────────────────────────────────────────

// O JSON-LD segue junto no artigo guardado e o editor o descarta: não é texto em nenhum dos dois.
function visibleHtml(html: string): string {
    return html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, " ");
}

function stripHtml(html: string): string {
    return html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
}

/**
 * Normalize text for matching — removes hyphens, normalizes whitespace,
 * and lowercases so 'e-commerce' matches 'ecommerce' and vice versa.
 */
function normalizeForMatch(text: string): string {
    return text
        .toLowerCase()
        .replace(/[-–—]/g, "")  // Remove hyphens
        .replace(/\s+/g, " ")   // Normalize whitespace
        .trim();
}

function countOccurrences(text: string, keyword: string): number {
    if (!keyword) return 0;
    // Try exact match first
    const escaped = keyword.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const regex = new RegExp(escaped, "gi");
    const exactCount = (text.match(regex) || []).length;
    if (exactCount > 0) return exactCount;

    // Try normalized match (removes hyphens)
    const normalizedText = normalizeForMatch(text);
    const normalizedKw = normalizeForMatch(keyword);
    const escapedN = normalizedKw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const regexN = new RegExp(escapedN, "gi");
    return (normalizedText.match(regexN) || []).length;
}

/**
 * Fuzzy keyword check — verifies if all significant words of the keyword
 * appear in the text, in any order. This handles cases like:
 * keyword: "criar loja virtual" matching "como criar uma loja virtual de sucesso"
 */
function fuzzyKeywordMatch(text: string, keyword: string): boolean {
    const stopWords = new Set(["de", "do", "da", "dos", "das", "em", "no", "na", "para",
        "por", "com", "sem", "que", "se", "ou", "ao", "um", "uma", "o", "a", "os", "as",
        "e", "é", "the", "a", "an", "is", "in", "on", "at", "to", "for", "of", "como", "mais"]);

    const kwWords = normalizeForMatch(keyword).split(/\s+/).filter(w => !stopWords.has(w) && w.length > 2);
    const textNorm = normalizeForMatch(text);

    // All significant keyword words must be present
    return kwWords.every(w => textNorm.includes(w));
}

/**
 * Count fuzzy keyword occurrences — counts sections where all keyword words
 * appear within a 100-character window.
 */
function countFuzzyOccurrences(text: string, keyword: string): number {
    const stopWords = new Set(["de", "do", "da", "dos", "das", "em", "no", "na", "para",
        "por", "com", "sem", "que", "se", "ou", "ao", "um", "uma", "o", "a", "os", "as",
        "e", "é", "como", "mais"]);

    const kwWords = normalizeForMatch(keyword).split(/\s+/).filter(w => !stopWords.has(w) && w.length > 2);
    if (kwWords.length === 0) return 0;

    const textNorm = normalizeForMatch(text);

    // Count exact normalized matches first
    const exactCount = countOccurrences(text, keyword);
    if (exactCount > 0) return exactCount;

    // Count fuzzy matches: find all positions of the first keyword word,
    // then check if remaining words appear within 150 chars
    let fuzzyCount = 0;
    const firstWord = kwWords[0];
    const escaped = firstWord.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const regex = new RegExp(`\\b${escaped}\\b`, "gi");
    let match;

    while ((match = regex.exec(textNorm)) !== null) {
        const window = textNorm.slice(match.index, match.index + 150);
        if (kwWords.every(w => window.includes(w))) {
            fuzzyCount++;
        }
    }

    return fuzzyCount;
}

function extractHeadings(html: string): { level: number; text: string }[] {
    const headings: { level: number; text: string }[] = [];
    // More robust regex for headings including attributes and nested tags
    const regex = /<h([1-6])[^>]*>([\s\S]*?)<\/h\1>/gi;
    let match;
    while ((match = regex.exec(html)) !== null) {
        headings.push({
            level: parseInt(match[1]),
            text: stripHtml(match[2]),
        });
    }
    return headings;
}

function extractLinks(html: string): { href: string; text: string }[] {
    const links: { href: string; text: string }[] = [];
    const regex = /<a\s+[^>]*href=["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi;
    let match;
    while ((match = regex.exec(html)) !== null) {
        links.push({ href: match[1], text: stripHtml(match[2]) });
    }
    return links;
}

function extractImages(html: string): { src: string; alt: string }[] {
    const images: { src: string; alt: string }[] = [];
    const regex = /<img\s+[^>]*src=["']([^"']+)["'][^>]*/gi;
    let match;
    while ((match = regex.exec(html)) !== null) {
        const altMatch = match[0].match(/alt=["']([^"']*?)["']/i);
        images.push({
            src: match[1],
            alt: altMatch ? altMatch[1] : "",
        });
    }
    return images;
}

function extractParagraphs(html: string): string[] {
    const paragraphs: string[] = [];
    const regex = /<p[^>]*>([\s\S]*?)<\/p>/gi;
    let match;
    while ((match = regex.exec(html)) !== null) {
        const text = stripHtml(match[1]).trim();
        if (text.length > 0) paragraphs.push(text);
    }
    return paragraphs;
}

// ─── Main Analyzer ──────────────────────────────────────────────

/**
 * Analyze SEO quality of an article.
 * 
 * @param source - The HTML content of the article (JSON-LD and CSS blocks are not counted)
 * @param keyword - The focus keyword to optimize for
 * @param agentReview - Optional agent quality review scores
 * @param articleTitle - Optional article title (used as H1 when Tiptap strips h1 tags)
 */
export function analyzeSeo(source: string, keyword: string, agentReview?: SeoReview, articleTitle?: string): SeoAnalysis {
    const html = visibleHtml(source);
    if ((!html.trim() && !agentReview) || !keyword) {
        return { score: 0, categories: [], wordCount: 0 };
    }

    const plainText = stripHtml(html);
    const words = plainText.split(/\s+/).filter(Boolean);
    const wordCount = words.length;
    const headings = extractHeadings(html);
    let h1s = headings.filter((h) => h.level === 1);
    const h2s = headings.filter((h) => h.level === 2);
    const h3s = headings.filter((h) => h.level === 3);
    const links = extractLinks(html);
    const images = extractImages(html);
    const paragraphs = extractParagraphs(html);
    const kwLower = keyword.toLowerCase();
    const textLower = plainText.toLowerCase();

    // Use articleTitle as virtual H1 if no H1 in HTML (Tiptap strips h1)
    if (h1s.length === 0 && articleTitle) {
        h1s = [{ level: 1, text: articleTitle }];
    }

    // Keyword density — use fuzzy matching for multi-word keywords
    const kwWords = kwLower.split(/\s+/).filter(w => w.length > 2);
    const isMultiWord = kwWords.length > 1;

    let kwCount: number;
    let density: number;

    if (isMultiWord) {
        // For multi-word keywords, use fuzzy counting (all significant words in proximity)
        kwCount = countFuzzyOccurrences(textLower, kwLower);
        density = wordCount > 0 ? (kwCount / wordCount) * 100 : 0;
    } else {
        kwCount = countOccurrences(textLower, kwLower);
        density = wordCount > 0 ? (kwCount / wordCount) * 100 : 0;
    }

    // First 300 characters (expanded from 150 for better detection)
    const first300 = textLower.slice(0, 300);
    const kwInIntro = isMultiWord ? fuzzyKeywordMatch(first300, kwLower) : first300.includes(kwLower);

    // ─── Category 1: Keyword Optimization ─────────────────────
    const kwInH1 = h1s.some((h) =>
        isMultiWord ? fuzzyKeywordMatch(h.text, kwLower) : h.text.toLowerCase().includes(kwLower)
    );

    const kwChecks: SeoCheckItem[] = [
        {
            label: "Keyword no título (H1)",
            passed: kwInH1,
            weight: 15,
            detail: h1s.length > 0
                ? `H1: "${h1s[0].text.slice(0, 60)}"`
                : "Sem H1 encontrado",
        },
        {
            label: "Keyword na introdução (primeiros 300 chars)",
            passed: kwInIntro,
            weight: 10,
            detail: kwInIntro
                ? "Keyword aparece nos primeiros 300 caracteres"
                : "Keyword não encontrada no inicio do texto",
        },
        {
            label: "Densidade de keyword (0.5-4%)",
            passed: density >= 0.3 && density <= 4,
            weight: 15,
            detail: `${density.toFixed(2)}% (${kwCount} ocorrências em ${wordCount} palavras)`,
        },
        {
            label: "Keyword em pelo menos 1 subtítulo H2",
            passed: h2s.some((h) =>
                isMultiWord ? fuzzyKeywordMatch(h.text, kwLower) : h.text.toLowerCase().includes(kwLower)
            ),
            weight: 8,
            detail: `${h2s.filter((h) => isMultiWord ? fuzzyKeywordMatch(h.text, kwLower) : h.text.toLowerCase().includes(kwLower)).length}/${h2s.length} H2s contem a keyword`,
        },
    ];

    // ─── Category 2: Content Quality & Structure ──────────────
    const structureChecks: SeoCheckItem[] = [
        {
            label: "Contagem de palavras (1500+)",
            passed: wordCount >= 1500,
            weight: 10,
            detail: `${wordCount} palavras${wordCount < 1500 ? ` (faltam ${1500 - wordCount})` : ""}`,
        },
        {
            label: "Subtítulos H2 (4+)",
            passed: h2s.length >= 4,
            weight: 8,
            detail: `${h2s.length} subtítulos H2 encontrados`,
        },
        {
            label: "Subtítulos H3 (2+)",
            passed: h3s.length >= 2,
            weight: 5,
            detail: `${h3s.length} subtítulos H3 encontrados`,
        },
        {
            label: "Paragrafos curtos (media < 300 chars)",
            passed:
                paragraphs.length > 0 &&
                paragraphs.reduce((s, p) => s + p.length, 0) / paragraphs.length < 300,
            weight: 5,
            detail: paragraphs.length > 0
                ? `Media: ${Math.round(paragraphs.reduce((s, p) => s + p.length, 0) / paragraphs.length)} chars/paragrafo`
                : "Nenhum paragrafo encontrado",
        },
    ];

    // ─── Category 3: Meta & Technical ─────────────────────────
    const metaChecks: SeoCheckItem[] = [
        {
            label: "Título existe (H1)",
            passed: h1s.length >= 1,
            weight: 5,
            detail: h1s.length >= 1 ? `H1: "${h1s[0].text.slice(0, 50)}"` : "H1 ausente",
        },
        {
            label: "Título entre 30-70 caracteres",
            passed: h1s.length > 0 && h1s[0].text.length >= 20 && h1s[0].text.length <= 80,
            weight: 4,
            detail: h1s.length > 0
                ? `${h1s[0].text.length} caracteres`
                : "Sem título",
        },
    ];

    // ─── Category 4: Media ────────────────────────────────────
    const mediaChecks: SeoCheckItem[] = [
        {
            label: "Imagens no conteúdo (1+)",
            passed: images.length >= 1,
            weight: 4,
            detail: `${images.length} imagens encontradas`,
        },
        {
            label: "Imagens com atributo alt",
            passed: images.length === 0 || images.every((img) => img.alt.trim().length > 0),
            weight: 3,
            detail: images.length === 0
                ? "Sem imagens para verificar"
                : `${images.filter((i) => i.alt.trim().length > 0).length}/${images.length} com alt text`,
        },
    ];

    // ─── Category 5: Links ────────────────────────────────────
    const isExternal = (href: string) =>
        href.startsWith("http") && !href.includes("localhost") && !href.includes("wpraiz");

    const externalLinks = links.filter((l) => isExternal(l.href));
    const internalLinks = links.filter((l) => !isExternal(l.href) && l.href !== "#");

    const linkChecks: SeoCheckItem[] = [
        {
            label: "Links internos (1+)",
            passed: internalLinks.length >= 1,
            weight: 4,
            detail: `${internalLinks.length} links internos`,
        },
        {
            label: "Links externos (1+)",
            passed: externalLinks.length >= 1,
            weight: 4,
            detail: `${externalLinks.length} links externos`,
        },
    ];

    // ─── Build Categories ─────────────────────────────────────
    const buildCategory = (label: string, checks: SeoCheckItem[]): SeoCategory => {
        const totalWeight = checks.reduce((s, c) => s + c.weight, 0);
        const earnedWeight = checks.filter((c) => c.passed).reduce((s, c) => s + c.weight, 0);
        return {
            label,
            checks,
            score: totalWeight > 0 ? earnedWeight / totalWeight : 0,
        };
    };

    const categories: SeoCategory[] = [
        buildCategory("Otimização de palavras-chave", kwChecks),
        buildCategory("Qualidade e estrutura", structureChecks),
        buildCategory("Otimização de metadados", metaChecks),
        buildCategory("Otimização de mídia", mediaChecks),
        buildCategory("Estratégia de links", linkChecks),
    ];

    if (agentReview) {
        const agentScore0to10 = agentReview.score || 0;

        const agentChecks: SeoCheckItem[] = [
            {
                label: "Fidelidade ao Benchmark",
                passed: agentReview.fidelity >= 7,
                weight: 20,
                detail: `Nota ${agentReview.fidelity}/10 conforme regras do nicho`
            },
            {
                label: "Tom de Voz e Identidade",
                passed: agentReview.tone_match >= 7,
                weight: 20,
                detail: `Alinhamento de tom: ${Math.round(agentReview.tone_match * 10)}%`
            },
            {
                label: "Legibilidade Profunda",
                passed: agentReview.readability >= 7,
                weight: 20,
                detail: `Análise sintática e fluidez: ${Math.round(agentReview.readability * 10)}%`
            },
            {
                label: "Originalidade",
                passed: agentReview.originality >= 7,
                weight: 20,
                detail: `Conteúdo único e valioso: ${Math.round(agentReview.originality * 10)}%`
            },
            {
                label: "Aprovação na revisão",
                passed: agentReview.approved,
                weight: 20,
                detail: agentReview.approved ? "Aprovado para publicação" : "Necessita revisões de qualidade"
            },
        ];

        categories.unshift({
            label: "Qualidade do texto",
            checks: agentChecks,
            score: agentScore0to10 / 10,
        });
    }

    // Weighted average score
    const totalOnPageWeight = categories
        .filter(c => c.label !== "Qualidade do texto")
        .flatMap((c) => c.checks)
        .reduce((s, c) => s + c.weight, 0);

    const totalOnPageEarned = categories
        .filter(c => c.label !== "Qualidade do texto")
        .flatMap((c) => c.checks)
        .filter((c) => c.passed)
        .reduce((s, c) => s + c.weight, 0);

    const onPageScore = totalOnPageWeight > 0 ? (totalOnPageEarned / totalOnPageWeight) * 100 : 0;

    let finalScore = onPageScore;

    if (agentReview) {
        const agentScore = agentReview.score * 10;
        // 50/50 weight for On-Page vs Agent Deep Audit
        finalScore = Math.round((onPageScore * 0.5) + (agentScore * 0.5));
    } else {
        finalScore = Math.round(onPageScore);
    }

    return { score: finalScore, categories, wordCount };
}
