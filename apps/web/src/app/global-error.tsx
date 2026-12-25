"use client";

/**
 * Usado quando o próprio layout raiz para: monta o próprio <html> e não conta
 * com a folha de estilo, por isso as cores estão escritas aqui.
 */

import { useEffect } from "react";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error("[painel]", error);
  }, [error]);

  return (
    <html lang="pt-BR">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 12,
          padding: 24,
          textAlign: "center",
          background: "#0B0F0D",
          color: "#D6DED9",
          fontFamily: 'system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
        }}
      >
        <h1 style={{ fontSize: 20, margin: 0 }}>GrowAds Painel parou</h1>
        <p style={{ fontSize: 14, color: "#8A968F", margin: 0 }}>Recarregue a página para abrir de novo.</p>
        <button
          type="button"
          onClick={reset}
          style={{
            minHeight: 40,
            padding: "0 16px",
            borderRadius: 6,
            border: "none",
            background: "#4ADE80",
            color: "#052E16",
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          Tentar de novo
        </button>
      </body>
    </html>
  );
}
