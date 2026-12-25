/**
 * Supabase (opcional) — cliente de navegador com chave anônima + RLS.
 *
 * Sem NEXT_PUBLIC_SUPABASE_URL e NEXT_PUBLIC_SUPABASE_ANON_KEY o SDK não é
 * baixado e quem chama usa o armazenamento local do navegador.
 */

import type { SupabaseClient } from "@supabase/supabase-js";

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";

export const supabaseConfigured = Boolean(supabaseUrl && supabaseAnonKey);

let client: Promise<SupabaseClient> | null = null;

/** Chame só depois de conferir `supabaseConfigured`. */
export function getSupabase(): Promise<SupabaseClient> {
    if (!supabaseConfigured) return Promise.reject(new Error("Supabase não configurado"));
    client ??= import("@supabase/supabase-js").then(({ createClient }) =>
        createClient(supabaseUrl, supabaseAnonKey),
    );
    return client;
}
