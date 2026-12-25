# Arquitetura

Duas peças, na sua máquina:

```
navegador ──> painel (Next.js, 127.0.0.1:4631)
                 │  repassa /api/v1/*
                 v
              API (FastAPI + LangGraph, 127.0.0.1:4632) ──> seu WordPress
                 │                                       └> serviços de IA e opcionais, se configurados
                 v
              .run/  (SQLite, imagens, segredo de sessão)
```

| Pasta | O que tem |
|---|---|
| `apps/web` | painel: telas, editor e as rotas de IA do próprio editor |
| `apps/agents/src/routers` | rotas da API |
| `apps/agents/src/nodes`, `squads`, `graph.py` | os agentes e a ordem em que trabalham |
| `apps/agents/src/services` | WordPress, modelo de IA, imagens, proteção de endereço |
| `apps/agents/src/core` | configuração, segurança da sessão, erros e log |
| `apps/agents/tests` | testes, com WordPress simulado e sem rede externa |

## Geração de um artigo

Um supervisor decide a próxima etapa. O caminho comum é: contexto, pesquisa, estrutura, escrita, ajuste de SEO, conferência de fatos e revisão. A revisão pode devolver o texto para mais uma volta, com limite de tentativas. O painel acompanha cada etapa em tempo real (SSE).

A conferência de fatos por consulta à base de conhecimento só roda com PostgreSQL e modelo configurado.

## Publicação

A API tenta primeiro o plugin **WPRaiz Content API Tool** (`/wp-json/wpraiz/v2`). Sem ele, usa a API do próprio WordPress (`/wp-json/wp/v2`). A autenticação é a senha de aplicativo, guardada cifrada com `FERNET_SECRET_KEY`.

Cada artigo tem um post. A API guarda no artigo o número e o site do post e, nos envios seguintes, atualiza o mesmo, ainda que o pedido venha de uma aba aberta antes do primeiro envio. Passa um envio por artigo de cada vez; essa vez vale dentro de um processo da API (o `make` sobe um só).

## Proteções

- **Entrada:** conta local por padrão (`AUTH_MODE=local`). `AUTH_MODE=firebase` é o caminho alternativo.
- **Sessão:** token assinado, enviado como `Authorization: Bearer`.
- **Endereço do site:** só `http` e `https`; o IP resolvido e os redirecionamentos são conferidos; rede interna é bloqueada, salvo `ALLOW_PRIVATE_SITES=1`.
- **API:** responde só pelos nomes de `ALLOWED_HOSTS` e às origens do CORS.

Com a API ligada, a lista de rotas está em `http://127.0.0.1:4632/docs`.
