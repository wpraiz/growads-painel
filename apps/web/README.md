# Painel (apps/web)

Interface em Next.js. Conversa com a API de `apps/agents`.

```bash
npm install
cp .env.example .env.local   # opcional
npm run dev                  # http://127.0.0.1:4631
```

Conferir antes de enviar mudança:

```bash
npm run typecheck
npm run lint
npm run build && npm start
```

Fluxo de ponta a ponta (primeiro acesso, conectar um WordPress simulado, gerar e publicar), sem chave nenhuma:

```bash
npm run build && node e2e/fluxo.mjs   # precisa do Chrome, de playwright-core e de ../agents/.venv
```

A API é esperada em `http://127.0.0.1:4632` (variável `BACKEND_URL`).
Firebase, Supabase e DataForSEO são opcionais; veja `.env.example`.
O login padrão é o local, da própria API, sem Firebase.
