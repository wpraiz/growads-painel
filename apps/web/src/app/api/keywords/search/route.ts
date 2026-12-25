import { NextRequest, NextResponse } from "next/server";
import { requireUser } from "@/lib/server-auth";

/**
 * DataForSEO Keywords API Proxy — WITH SERVER-SIDE CACHE
 * POST /api/keywords/search
 *
 * Proxies requests to DataForSEO Keywords Data API.
 * Supports: search_volume/live, keyword_suggestions/live, domain_keywords
 *
 * CACHE: In-memory Map with 24h TTL. Evita repetir consulta paga.
 * Pass `skipCache: true` in body to bypass cache.
 */

const DATAFORSEO_AUTH = process.env.DATAFORSEO_AUTH || "";
const BASE_URL = process.env.DATAFORSEO_BASE_URL || "https://api.dataforseo.com/v3";

// ─── Cache ──────────────────────────────────────────────────────

const CACHE_TTL_MS = 24 * 60 * 60 * 1000; // 24 hours

interface CacheEntry {
    data: unknown;
    timestamp: number;
    action: string;
}

const cache = new Map<string, CacheEntry>();

function getCacheKey(action: string, params: Record<string, unknown>): string {
    // Sort keys for deterministic hashing
    const sortedParams = Object.keys(params)
        .sort()
        .reduce((obj: Record<string, unknown>, key) => {
            if (key !== "skipCache") obj[key] = params[key];
            return obj;
        }, {});
    return `${action}:${JSON.stringify(sortedParams)}`;
}

function getFromCache(key: string): CacheEntry | null {
    const entry = cache.get(key);
    if (!entry) return null;
    if (Date.now() - entry.timestamp > CACHE_TTL_MS) {
        cache.delete(key);
        return null;
    }
    return entry;
}

function setCache(key: string, action: string, data: unknown): void {
    cache.set(key, { data, timestamp: Date.now(), action });
    // Evict old entries (keep max 500)
    if (cache.size > 500) {
        const oldest = [...cache.entries()]
            .sort((a, b) => a[1].timestamp - b[1].timestamp)
            .slice(0, cache.size - 400);
        for (const [k] of oldest) cache.delete(k);
    }
}

// ─── DataForSEO API Call ────────────────────────────────────────

interface SearchVolumeRequest {
    keywords: string[];
    location_code?: number;   // 2076 = Brazil
    language_code?: string;   // "pt"
}

interface KeywordSuggestionsRequest {
    keyword: string;
    location_code?: number;
    language_code?: string;
    limit?: number;
}

async function callDataForSEO(endpoint: string, body: unknown[]) {
    const res = await fetch(`${BASE_URL}${endpoint}`, {
        method: "POST",
        headers: {
            "Authorization": `Basic ${DATAFORSEO_AUTH}`,
            "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
    });

    if (!res.ok) {
        const text = await res.text();
        throw new Error(`DataForSEO error ${res.status}: ${text}`);
    }

    return res.json();
}

// ─── Route Handler ──────────────────────────────────────────────

export async function POST(request: NextRequest) {
    try {
        const auth = await requireUser(request);
        if (auth instanceof Response) return auth;

        if (!DATAFORSEO_AUTH) {
            return NextResponse.json(
                { error: "Pesquisa de palavras-chave não configurada (DATAFORSEO_AUTH)." },
                { status: 503 },
            );
        }

        const body = await request.json();
        const { action, skipCache = false, ...params } = body;

        // Check cache first (unless skipped)
        const cacheKey = getCacheKey(action, params);
        if (!skipCache) {
            const cached = getFromCache(cacheKey);
            if (cached) {
                return NextResponse.json({
                    ...cached.data as Record<string, unknown>,
                    cached: true,
                    cache_age_minutes: Math.round((Date.now() - cached.timestamp) / 60000),
                });
            }
        }

        let responseData: Record<string, unknown>;

        if (action === "search_volume") {
            const { keywords, location_code, language_code = "pt" } = params as SearchVolumeRequest;

            if (!keywords?.length) {
                return NextResponse.json({ error: "keywords array is required" }, { status: 400 });
            }

            // V16: Ensure location_code is a Number (DataForSEO strictly requires integer)
            const resolvedLocation = location_code ? Number(location_code) : 2076;

            const data = await callDataForSEO("/keywords_data/google_ads/search_volume/live", [
                {
                    keywords: keywords.slice(0, 100),
                    location_code: resolvedLocation,
                    language_code,
                },
            ]);

            const results = data?.tasks?.[0]?.result?.map((r: Record<string, unknown>) => ({
                keyword: r.keyword,
                search_volume: r.search_volume,
                competition: r.competition,
                competition_index: r.competition_index,
                cpc: r.cpc,
                low_bid: r.low_top_of_page_bid,
                high_bid: r.high_top_of_page_bid,
                monthly_searches: r.monthly_searches,
            })) || [];

            responseData = { success: true, results, cost: data?.cost };

        } else if (action === "keyword_suggestions") {
            const { keyword, location_code, language_code = "pt", limit = 50 } = params as KeywordSuggestionsRequest;

            if (!keyword) {
                return NextResponse.json({ error: "keyword is required" }, { status: 400 });
            }

            const resolvedLocation = location_code ? Number(location_code) : 2076;

            const data = await callDataForSEO("/keywords_data/google_ads/keywords_for_keywords/live", [
                {
                    keywords: [keyword],
                    location_code: resolvedLocation,
                    language_code,
                },
            ]);

            const results = (data?.tasks?.[0]?.result || [])
                .slice(0, limit)
                .map((r: Record<string, unknown>) => ({
                    keyword: r.keyword,
                    search_volume: r.search_volume,
                    competition: r.competition,
                    competition_index: r.competition_index,
                    cpc: r.cpc,
                    low_bid: r.low_top_of_page_bid,
                    high_bid: r.high_top_of_page_bid,
                }));

            responseData = { success: true, results, cost: data?.cost };

        } else if (action === "domain_keywords") {
            const { domain, location_code, language_code = "pt", limit = 100 } = params;

            if (!domain) {
                return NextResponse.json({ error: "domain is required" }, { status: 400 });
            }

            const resolvedLocation = location_code ? Number(location_code) : 2076;

            const data = await callDataForSEO("/dataforseo_labs/google/ranked_keywords/live", [
                {
                    target: domain,
                    location_code: resolvedLocation,
                    language_code,
                    limit,
                    order_by: ["keyword_data.keyword_info.search_volume,desc"],
                },
            ]);

            const items = data?.tasks?.[0]?.result?.[0]?.items || [];
            const results = items.map((item: Record<string, unknown>) => {
                const kwData = item.keyword_data as Record<string, unknown> || {};
                const kwInfo = kwData.keyword_info as Record<string, unknown> || {};
                const rankInfo = item.ranked_serp_element as Record<string, unknown> || {};
                const serpItem = rankInfo.serp_item as Record<string, unknown> || {};

                return {
                    keyword: kwData.keyword,
                    search_volume: kwInfo.search_volume,
                    competition: kwInfo.competition,
                    cpc: kwInfo.cpc,
                    position: serpItem.rank_absolute,
                    url: serpItem.url,
                };
            });

            responseData = {
                success: true,
                total: data?.tasks?.[0]?.result?.[0]?.total_count || 0,
                results,
                cost: data?.cost,
            };

        } else {
            return NextResponse.json({ error: "Invalid action. Use: search_volume, keyword_suggestions, domain_keywords" }, { status: 400 });
        }

        // Store in cache
        setCache(cacheKey, action, responseData);

        return NextResponse.json({
            ...responseData,
            cached: false,
        });

    } catch (error) {
        console.error("DataForSEO API error:", error);
        return NextResponse.json(
            { error: "A pesquisa de palavras-chave não foi concluída. Tente de novo em instantes." },
            { status: 500 }
        );
    }
}
