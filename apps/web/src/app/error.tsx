"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function RouteError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error("[painel]", error);
  }, [error]);

  return (
    <div role="alert" className="flex min-h-[70vh] flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Esta tela parou</h1>
      <p className="max-w-sm text-sm" style={{ color: "var(--text-muted)" }}>
        Um erro interrompeu a tela. Tente de novo ou volte ao Início.
      </p>
      {error.message && (
        <pre
          className="max-h-28 max-w-full overflow-auto rounded-md p-3 text-left text-xs"
          style={{ background: "var(--bg-surface)", color: "var(--text-muted)", fontFamily: "var(--font-mono)" }}
        >
          {error.message}
        </pre>
      )}
      <div className="mt-2 flex flex-wrap justify-center gap-2">
        <button type="button" onClick={reset} className="b2b-button-primary">Tentar de novo</button>
        <Link href="/dashboard" className="ga-touch b2b-button-secondary">Ir para o Início</Link>
      </div>
    </div>
  );
}
