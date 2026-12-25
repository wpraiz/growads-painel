import { createGoogleGenerativeAI } from "@ai-sdk/google";
import { streamText, convertToModelMessages, type UIMessage } from "ai";

const google = createGoogleGenerativeAI({ apiKey: AI_KEY });
import { NextRequest } from "next/server";
import { AI_KEY, aiNotConfigured, requireUser } from "@/lib/server-auth";

export const runtime = "nodejs";
export const maxDuration = 30;

const BASE_SYSTEM_PROMPT = `You are an Expert Editor Assistant for GrowAds Painel.
Your role is to help users refine, rewrite, and improve their article content.

SPECIAL MODE: DEEPEN (Aprofundar)
If the user asks to deepen, expand, or add more details:
- Act as a Senior Content Researcher.
- Provide practical examples, and expert insights. Never invent statistics, quotes or sources.
- Add at least 300-400 words of substance.
- Maintain an authoritative, helpful tone.

Rules:
- Be concise and direct in explanations, but deep in content generation.
- When asked to rewrite or deepen, return ONLY the new HTML text without preamble.
- Preserve HTML formatting (bold, headings, lists) when rewriting.
- maintain Brazilian Portuguese language.`;

export async function POST(req: NextRequest) {
    try {
        const auth = await requireUser(req);
        if (auth instanceof Response) return auth;
        if (!AI_KEY) return aiNotConfigured();

        const body = await req.json();
        const { messages: rawMessages, selectedText, articleContent, articleTitle } = body;

        // Build system prompt with article context
        let systemPrompt = BASE_SYSTEM_PROMPT;
        if (articleContent) {
            systemPrompt += `\n\n--- ARTICLE BEING EDITED ---\nTitle: ${articleTitle || "Untitled"}\n\n${articleContent.slice(0, 8000)}\n--- END OF ARTICLE ---`;
        }

        // Convert UIMessages (with parts) to ModelMessages (with content)
        const modelMessages = await convertToModelMessages(rawMessages as UIMessage[]);

        // If there's selected text, prepend it as context to the last user message
        if (selectedText && modelMessages.length > 0) {
            const lastMsg = modelMessages[modelMessages.length - 1];
            if (lastMsg.role === "user") {
                // Prepend selected text context to the user's text content
                const existingContent = Array.isArray(lastMsg.content)
                    ? lastMsg.content.map((p) => ("text" in p ? p.text : "")).join("")
                    : String(lastMsg.content);

                modelMessages[modelMessages.length - 1] = {
                    ...lastMsg,
                    content: `[SELECTED TEXT FROM ARTICLE]\n${selectedText}\n[END SELECTED TEXT]\n\n${existingContent}`,
                };
            }
        }

        const result = await streamText({
            model: google("gemini-2.5-flash-lite"),
            system: systemPrompt,
            messages: modelMessages,
        });

        return result.toTextStreamResponse();
    } catch (error) {
        console.error("[/api/chat] Error:", error);
        return new Response(
            JSON.stringify({ error: "O assistente não respondeu. Tente de novo." }),
            { status: 500, headers: { "Content-Type": "application/json" } }
        );
    }
}
