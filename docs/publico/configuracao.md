# Configuração

Nenhum serviço externo é obrigatório. Tudo abaixo vem de variável de ambiente.

| Peça | Arquivo | Exemplo com todas as variáveis |
|---|---|---|
| API | `apps/agents/.env` | [`apps/agents/.env.example`](../../apps/agents/.env.example) |
| Painel | `apps/web/.env.local` | [`apps/web/.env.example`](../../apps/web/.env.example) |

A variável definida no ambiente vale mais que a do arquivo. Também dá para passar na hora: `make dev LLM_PROVIDER=fake`. A API lê, nesta ordem, `apps/agents/.env.local`, `apps/agents/.env`, `.env.local` e `.env` na raiz.

## API

### Ambiente e servidor

| Variável | Padrão | Para que serve |
|---|---|---|
| `ENV` | `development` | `production` passa a exigir `AUTH_SECRET` e `SETUP_TOKEN` |
| `CLOUD_RUN` | vazio | preenchida pelo Cloud Run; vale como produção |
| `DATA_DIR` | `.run/` | pasta do SQLite, das imagens e do segredo de desenvolvimento |
| `LOG_LEVEL` | `INFO` | detalhe do log |
| `API_BASE_URL` | `http://127.0.0.1:4632` | endereço público da API, usado nos links de imagem e pagamento |
| `FRONTEND_URL` | `http://localhost:4631` | endereço do painel |
| `CORS_ORIGINS` | painel na porta 4631 | origens de navegador aceitas, separadas por vírgula |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | nomes pelos quais a API responde |
| `RATE_LIMIT_DEFAULT` | `240/minute` | limite geral de pedidos |
| `MAX_CONCURRENT_GENERATIONS` | `5` | gerações ao mesmo tempo |
| `SKIP_DOTENV` | vazio | `1` não lê arquivos `.env` |

### Banco

| Variável | Padrão | Para que serve |
|---|---|---|
| `DATABASE_URL` | SQLite em `DATA_DIR/growads.db` | PostgreSQL: `postgresql+asyncpg://...` |
| `DB_HOST` | vazio | alternativa à `DATABASE_URL`, só PostgreSQL |
| `DB_PORT` | `6543` | idem |
| `DB_USER` | `postgres` | idem |
| `DB_PASSWORD` | vazio | idem |
| `DB_NAME` | `postgres` | idem |
| `DB_SSL` | `true` | conexão cifrada com o PostgreSQL |
| `DB_POOLER` | `false` | ligue quando houver um agrupador de conexões na frente |

### Entrada

| Variável | Padrão | Para que serve |
|---|---|---|
| `AUTH_MODE` | `local` | `local` ou `firebase` |
| `AUTH_SECRET` | gerado em `DATA_DIR/auth_secret` | assina a sessão; em produção é obrigatório, com 32 caracteres ou mais |
| `SESSION_TTL_HOURS` | `168` | validade da sessão |
| `SETUP_TOKEN` | vazio | código pedido no primeiro acesso; obrigatório em produção |
| `FIREBASE_PROJECT_ID` | vazio | só com `AUTH_MODE=firebase` |
| `FIREBASE_SERVICE_ACCOUNT_KEY` | vazio | caminho do JSON da conta de serviço |

### Site conectado

| Variável | Padrão | Para que serve |
|---|---|---|
| `FERNET_SECRET_KEY` | criada pelo `make setup` | cifra a senha de aplicativo; necessária para guardar o site |
| `ALLOW_PRIVATE_SITES` | `0` | `1` libera WordPress local ou em rede privada |

### Modelo de IA

| Variável | Padrão | Para que serve |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini` ou `fake` (texto fixo, sem rede) |
| `GOOGLE_API_KEY` | vazio | chave do Gemini |
| `GOOGLE_AI_API_KEY` | vazio | nome alternativo para a mesma chave |
| `LLM_MODEL` | `gemini-2.5-flash` | modelo padrão |
| `WRITER_MODEL` | vazio | modelo só da escrita |
| `OUTLINE_MODEL` | vazio | modelo só da estrutura |
| `ONBOARDING_MODEL` | vazio | modelo só da análise inicial do site |
| `EXPANDER_MODEL` | vazio | modelo só da expansão de texto |
| `IMAGE_MODEL` | vazio | modelo de imagem; vazio tenta os padrões em ordem |
| `EMBEDDING_MODEL` | `gemini-embedding-001` | modelo de busca por sentido |

### Cobrança

Desligada por padrão: uso local sem limite.

| Variável | Padrão | Para que serve |
|---|---|---|
| `BILLING` | `off` | `on` liga créditos e cobrança |
| `MERCADOPAGO_ACCESS_TOKEN` | vazio | pagamento |
| `MERCADOPAGO_WEBHOOK_SECRET` | vazio | confere o aviso de pagamento |

### Serviços opcionais

| Variável | Padrão | Para que serve |
|---|---|---|
| `SUPABASE_URL` | vazio | imagens no Supabase; sem ele, em disco |
| `SUPABASE_SERVICE_KEY` | vazio | idem |
| `SUPABASE_STORAGE_BUCKET` | `growads-images` | idem |
| `POSTHOG_API_KEY` | vazio | eventos de uso; sem chave, nada é enviado |
| `POSTHOG_HOST` | `https://us.i.posthog.com` | idem |
| `DATAFORSEO_USERNAME` | vazio | análise de conteúdo |
| `DATAFORSEO_PASSWORD` | vazio | idem |
| `DATAFORSEO_AUTH` | vazio | usuário e senha já em base64 |
| `TAVILY_API_KEY` | vazio | pesquisa na web para o artigo |
| `APIFY_API_TOKEN` | vazio | pesquisa na web para o artigo |

## Painel

Tudo que começa com `NEXT_PUBLIC_` vai para o navegador: nunca coloque senha ou chave secreta nesses campos. Os valores `NEXT_PUBLIC_` e o endereço da API são lidos na hora do `make build`.

| Variável | Padrão | Para que serve |
|---|---|---|
| `BACKEND_URL` | `http://127.0.0.1:4632` | endereço da API visto pelo servidor do painel |
| `NEXT_PUBLIC_BACKEND_URL` | vazio | alternativa a `BACKEND_URL` |
| `NEXT_PUBLIC_API_URL` | vazio | o navegador chama a API direto (exige CORS) |
| `GOOGLE_GENERATIVE_AI_API_KEY` | vazio | IA dentro do editor e sugestões |
| `GOOGLE_AI_API_KEY` | vazio | nome alternativo para a mesma chave |
| `NEXT_PUBLIC_FIREBASE_API_KEY` | vazio | entrada pelo Firebase (opcional) |
| `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN` | vazio | idem |
| `NEXT_PUBLIC_FIREBASE_PROJECT_ID` | vazio | idem |
| `NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET` | vazio | idem |
| `NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID` | vazio | idem |
| `NEXT_PUBLIC_FIREBASE_APP_ID` | vazio | idem |
| `NEXT_PUBLIC_SUPABASE_URL` | vazio | predefinições fora do navegador (opcional) |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | vazio | idem |
| `SUPABASE_URL` | vazio | envio de imagem no editor |
| `SUPABASE_SERVICE_KEY` | vazio | idem, só no servidor |
| `SUPABASE_STORAGE_BUCKET` | `wpraiz-images` | idem |
| `DATAFORSEO_AUTH` | vazio | pesquisa de palavras-chave |
| `DATAFORSEO_BASE_URL` | endpoint oficial | outro endereço da mesma API |
| `NEXT_TELEMETRY_DISABLED` | `1` pelo `make` | telemetria do Next.js desligada |
