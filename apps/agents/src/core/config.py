"""
Configuração da API, em um lugar só.

Tudo vem de variável de ambiente; a lista completa está em `apps/agents/.env.example`.
Arquivos `.env.local` e `.env` (em `apps/agents` e na raiz) são carregados se existirem,
sem sobrepor o que já está no ambiente. `SKIP_DOTENV=1` desliga essa leitura.
"""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "GrowAds Painel API"
APP_VERSION = "0.1.0"
USER_AGENT = f"GrowAdsPainel/{APP_VERSION}"

_AGENTS_DIR = Path(__file__).resolve().parents[2]
_PROJECT_ROOT = _AGENTS_DIR.parents[1] if len(_AGENTS_DIR.parents) > 1 else _AGENTS_DIR

if os.getenv("SKIP_DOTENV", "") != "1":
    for _dir in (_AGENTS_DIR, _PROJECT_ROOT):
        load_dotenv(_dir / ".env.local")
        load_dotenv(_dir / ".env")

DEFAULT_CORS_ORIGINS = "http://localhost:4631,http://127.0.0.1:4631"
DEFAULT_ALLOWED_HOSTS = "localhost,127.0.0.1,[::1]"

# Modelos que o pedido de geração pode escolher.
ALLOWED_MODELS = (
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
)

# Tentados em ordem quando `IMAGE_MODEL` está vazio.
DEFAULT_IMAGE_MODELS = ("gemini-3-pro-image-preview", "gemini-2.5-flash-image")


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    """Cada campo é uma variável de ambiente com o mesmo nome em maiúsculas."""

    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False, populate_by_name=True)

    # Ambiente e servidor
    env: str = "development"
    cloud_run: str = ""
    data_dir: str = ""
    log_level: str = "INFO"
    api_base_url: str = "http://127.0.0.1:4632"
    frontend_url: str = "http://localhost:4631"
    cors_origins: str = ""
    allowed_hosts: str = DEFAULT_ALLOWED_HOSTS
    rate_limit_default: str = "240/minute"
    max_concurrent_generations: int = 5

    # Banco
    database_url: str = ""
    db_host: str = ""
    db_port: int = 6543
    db_user: str = "postgres"
    db_password: str = ""
    db_name: str = "postgres"
    db_ssl: bool = True
    db_pooler: bool = False

    # Autenticação
    auth_mode: str = "local"
    auth_secret: str = ""
    session_ttl_hours: int = 168
    setup_token: str = ""
    firebase_project_id: str = ""
    firebase_service_account_key: str = ""

    # Segurança de acesso ao site do usuário e cifra de credenciais
    fernet_secret_key: str = ""
    allow_private_sites: bool = False

    # Modelo de IA
    llm_provider: str = "gemini"
    google_api_key: str = Field(
        default="", validation_alias=AliasChoices("google_api_key", "google_ai_api_key")
    )
    llm_model: str = "gemini-2.5-flash"
    writer_model: str = ""
    outline_model: str = ""
    onboarding_model: str = ""
    expander_model: str = ""
    image_model: str = ""
    embedding_model: str = "gemini-embedding-001"

    # Cobrança
    billing: str = "off"
    mercadopago_access_token: str = ""
    mercadopago_webhook_secret: str = ""

    # Serviços opcionais
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_storage_bucket: str = "growads-images"
    posthog_api_key: str = ""
    posthog_host: str = "https://us.i.posthog.com"
    dataforseo_username: str = ""
    dataforseo_password: str = ""
    dataforseo_auth: str = ""
    tavily_api_key: str = ""
    apify_api_token: str = ""

    # ─── Derivados ────────────────────────────────────────────
    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() == "production" or bool(self.cloud_run)

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir).expanduser() if self.data_dir else _PROJECT_ROOT / ".run"

    @property
    def billing_on(self) -> bool:
        return self.billing.strip().lower() == "on"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = _csv(self.cors_origins or DEFAULT_CORS_ORIGINS)
        if self.frontend_url:
            origins.append(self.frontend_url.rstrip("/"))
        # "*" não entra: a lista é sempre explícita.
        return list(dict.fromkeys(o.rstrip("/") for o in origins if o != "*"))

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.lower() for h in _csv(self.allowed_hosts)]


@lru_cache
def get_settings() -> Settings:
    """Configuração em cache. `get_settings.cache_clear()` relê o ambiente."""
    return Settings()
