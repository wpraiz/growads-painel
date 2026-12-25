import type { NextConfig } from "next";

// Mesma ordem de src/lib/config.ts: o repasse e o resto do painel falam com a mesma API.
const BACKEND_URL =
  process.env.BACKEND_URL ||
  process.env.NEXT_PUBLIC_BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://127.0.0.1:4632";

const nextConfig: NextConfig = {
  reactCompiler: true,

  // `next dev` escreveria um AGENTS.md na pasta de quem baixou o código.
  agentRules: false,

  experimental: {
    // O repasse corta em 30 s por padrão; publicar (com imagem) passa disso.
    proxyTimeout: 10 * 60 * 1000,
  },

  // Standalone output — produces a self-contained server (ideal for Docker/Cloud Run)
  output: "standalone",

  /**
   * API Proxy — Resolves CORS natively.
   * Frontend calls /api/v1/* → proxied to FastAPI backend.
   * In production (Cloud Run), BACKEND_URL points to the internal service URL.
   */
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${BACKEND_URL}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
