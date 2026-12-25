# GrowAds Painel. `make` sozinho mostra os comandos.
# Variável passada na linha chega aos programas: `make dev LLM_PROVIDER=fake`.

VENV := apps/agents/.venv
PY := $(VENV)/bin/python

# O Next.js coleta telemetria por padrão. Aqui fica desligada.
export NEXT_TELEMETRY_DISABLED ?= 1

.PHONY: ajuda setup dev test lint build

ajuda:
	@echo "make setup   instala a API e o painel"
	@echo "make dev     liga a API (127.0.0.1:4632) e o painel (127.0.0.1:4631)"
	@echo "make test    testes da API"
	@echo "make lint    linter da API, linter e tipos do painel"
	@echo "make build   versão de produção do painel"

setup:
	test -x $(PY) || uv venv --python 3.12 $(VENV)
	uv pip sync --python $(PY) apps/agents/requirements.lock
	npm ci --prefix apps/web
	@test -f apps/agents/.env || { \
		umask 077; \
		chave=$$($(PY) -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())') && \
		printf 'FERNET_SECRET_KEY=%s\n' "$$chave" > apps/agents/.env && \
		echo "Criado apps/agents/.env com a chave que cifra a senha do WordPress. Guarde esse arquivo."; \
	}

# Ctrl+C encerra os dois. Só o processo da API que este comando abriu é encerrado.
dev:
	@echo "Painel: http://127.0.0.1:4631 · API: http://127.0.0.1:4632 · Ctrl+C encerra os dois"
	@(cd apps/agents/src && exec ../.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 4632 --no-proxy-headers) & api=$$!; \
	trap 'kill $$api 2>/dev/null' EXIT; trap 'exit 130' INT TERM; \
	npm run dev --prefix apps/web

test:
	cd apps/agents && .venv/bin/python -m pytest tests -q

lint:
	cd apps/agents && .venv/bin/ruff check src tests
	npm run lint --prefix apps/web
	npm run typecheck --prefix apps/web

build:
	npm run build --prefix apps/web
