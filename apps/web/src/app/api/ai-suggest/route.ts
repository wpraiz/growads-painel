import { createGoogleGenerativeAI } from "@ai-sdk/google";
import { generateText } from "ai";
import { NextRequest, NextResponse } from "next/server";
import { AI_KEY, aiNotConfigured, requireUser } from "@/lib/server-auth";

export const runtime = "nodejs";
export const maxDuration = 10;

// Explicitly initialize Google Provider to bypass Next.js Turbopack env issues
const google = createGoogleGenerativeAI({ apiKey: AI_KEY });

/**
 * AI Suggest Endpoint — Fast Actions
 * POST /api/ai-suggest
 *
 * Uses gemini-2.0-flash-lite for sub-second suggestions.
 * Input: { field, context }
 * Output: { suggestion } or { suggestions: [] }
 */

type SuggestField = "title" | "audience" | "keywords" | "keyword" | "tone" | "intent" | "structure";

interface SuggestRequest {
    field: SuggestField;
    context: {
        keyword?: string;
        niche?: string;
        topic?: string;
        intent?: string;
        brand_name?: string;
        tone?: string;
        existing_keywords?: string[];
    };
}

// Shorter, faster prompts — optimized for speed
const PROMPTS: Record<SuggestField, (ctx: SuggestRequest["context"]) => string> = {
    keyword: (ctx) =>
        `Sugira 1 palavra-chave foco ideal (alta conversão/busca e baixa/média concorrência) PT-BR para um artigo no nicho ${ctx.niche || "geral"}.${ctx.topic ? ` Tópico: ${ctx.topic}` : ""} Responda APENAS a keyword, sem aspas ou explicação.`,

    intent: (ctx) =>
        `Melhor intenção de busca para a keyword "${ctx.keyword || "tema"}". Responda UMA palavra: informational, transactional ou navigational.`,

    title: (ctx) =>
        `Título SEO em PT-BR, 50-65 chars, com keyword "${ctx.keyword || "tema"}". Nicho: ${ctx.niche || "geral"}.${ctx.topic ? ` Contexto: ${ctx.topic}` : ""} Responda APENAS o título.`,

    audience: (ctx) =>
        `Descreva em 2 frases curtas o público-alvo para artigo sobre "${ctx.keyword || "tema"}" no nicho ${ctx.niche || "geral"}.${ctx.intent ? ` Intenção: ${ctx.intent}` : ""} PT-BR. Apenas a descrição.`,

    keywords: (ctx) =>
        `5 keywords long-tail PT-BR para "${ctx.keyword || "tema"}" (${ctx.niche || "geral"}).${ctx.existing_keywords?.length ? ` NAO repetir: ${ctx.existing_keywords.join(", ")}` : ""} Uma por linha, sem número.`,

    tone: (ctx) =>
        `Melhor tom para conteúdo no nicho ${ctx.niche || "geral"}. Responda UMA palavra: formal, casual, técnico ou didático.`,

    structure: (ctx) =>
        `Blocos ideais para artigo sobre "${ctx.keyword || "tema"}" (${ctx.niche || "geral"}). Escolha 4-6 de: Introdução, Pontos-chave, Benefícios, Comparativo, Passo-a-passo, CTA, Conclusão, FAQs. Separados por vírgula.`,
};

export async function POST(request: NextRequest) {
    try {
        const auth = await requireUser(request);
        if (auth instanceof Response) return auth;
        if (!AI_KEY) return aiNotConfigured();

        const body: SuggestRequest = await request.json();
        const { field, context } = body;

        if (!field || !PROMPTS[field]) {
            return NextResponse.json(
                { error: `Invalid field. Use: ${Object.keys(PROMPTS).join(", ")}` },
                { status: 400 }
            );
        }

        const prompt = PROMPTS[field](context);

        // V16: Use standard gemini-2.0-flash (more reliable for all keys)
        const { text } = await generateText({
            model: google("gemini-2.5-flash-lite"),
            prompt,
            temperature: 0.7,
        });

        const trimmed = text.trim();

        // For keywords and structure, return as array
        if (field === "keywords" || field === "structure") {
            const items = trimmed
                .split(/[\n,]/)
                .map((s) => s.replace(/^\d+[\.\)\-]\s*/, "").trim())
                .filter(Boolean);
            return NextResponse.json({ suggestions: items });
        }

        return NextResponse.json({ suggestion: trimmed });

    } catch (error) {
        console.error("[/api/ai-suggest] Error:", error);
        return NextResponse.json(
            { error: "A sugestão não veio. Tente de novo em instantes." },
            { status: 500 }
        );
    }
}
