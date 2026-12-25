"""
Acesso ao modelo de IA, em um lugar só.

`LLM_PROVIDER=gemini` (padrão) usa a API do Google e precisa de `GOOGLE_API_KEY`.
`LLM_PROVIDER=fake` devolve respostas fixas, sem rede, para teste.
Sem configuração, quem chama recebe `NotConfigured` (resposta 503).
"""

import asyncio
import logging

from core.config import ALLOWED_MODELS, DEFAULT_IMAGE_MODELS, get_settings
from core.errors import NotConfigured
from services import fake_llm

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
RETRY_BASE_DELAY = 2
_NOT_CONFIGURED = (
    "Modelo de IA não configurado. Defina GOOGLE_API_KEY (ou LLM_PROVIDER=fake para testar)."
)

_client = None
_client_key = ""


class LLMError(Exception):
    """O modelo foi chamado e não devolveu resposta."""


def provider() -> str:
    return get_settings().llm_provider.strip().lower()


def is_configured() -> bool:
    if provider() == "fake":
        return True
    return provider() == "gemini" and bool(get_settings().google_api_key)


def ensure_configured() -> None:
    if is_configured():
        return
    if provider() not in ("gemini", "fake"):
        raise NotConfigured("LLM_NOT_CONFIGURED", "LLM_PROVIDER precisa ser 'gemini' ou 'fake'.")
    raise NotConfigured("LLM_NOT_CONFIGURED", _NOT_CONFIGURED)


def resolve_model(role: str = "", requested: str | None = None) -> str:
    """Modelo pedido (se permitido), senão o da função (`<ROLE>_MODEL`), senão `LLM_MODEL`."""
    if provider() == "fake":
        return "fake"
    if requested and requested in ALLOWED_MODELS:
        return requested
    settings = get_settings()
    return (getattr(settings, f"{role}_model", "") if role else "") or settings.llm_model


def _gemini():
    global _client, _client_key
    ensure_configured()
    from google import genai

    key = get_settings().google_api_key
    if _client is None or key != _client_key:
        _client, _client_key = genai.Client(api_key=key), key
    return _client


async def generate_text(
    prompt: str,
    *,
    system: str | None = None,
    model: str | None = None,
    temperature: float = 0.7,
    max_output_tokens: int = 8192,
    thinking_budget: int = 0,
    json_mode: bool = False,
    purpose: str = "text",
    context: dict | None = None,
) -> tuple[str, dict]:
    """Devolve `(texto, uso)`. `purpose` e `context` só interessam ao modelo de teste."""
    ensure_configured()
    if provider() == "fake":
        text = fake_llm.generate(purpose, prompt, context or {})
        return text, {"prompt_tokens": len(prompt.split()), "completion_tokens": len(text.split())}

    from google.genai import types

    model = model or resolve_model()
    config: dict = {"temperature": temperature, "max_output_tokens": max_output_tokens}
    if system:
        config["system_instruction"] = system
    if json_mode:
        config["response_mime_type"] = "application/json"
    if thinking_budget and "2.5" in model:
        config["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)

    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = await _gemini().aio.models.generate_content(
                model=model, contents=prompt, config=types.GenerateContentConfig(**config)
            )
            usage = {}
            if response.usage_metadata:
                usage = {
                    "prompt_tokens": response.usage_metadata.prompt_token_count or 0,
                    "completion_tokens": response.usage_metadata.candidates_token_count or 0,
                }
            text = (response.text or "").strip()
            if not text:
                raise LLMError("o modelo devolveu resposta vazia")
            return text, usage
        except Exception as exc:
            last_error = exc
            logger.warning("Tentativa %s/%s no modelo %s: %s", attempt, MAX_RETRIES, model, type(exc).__name__)
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_BASE_DELAY**attempt)
    raise LLMError(f"O modelo {model} não respondeu ({type(last_error).__name__}).")


def strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    return text.strip()


async def embed(text: str) -> list[float] | None:
    """Vetor de 768 posições para busca por semelhança."""
    ensure_configured()
    if provider() == "fake":
        return fake_llm.embedding(text)

    from google.genai import types

    response = await _gemini().aio.models.embed_content(
        model=get_settings().embedding_model,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=768),
    )
    return response.embeddings[0].values if response and response.embeddings else None


async def generate_image(prompt: str) -> bytes:
    """Imagem 16:9. Tenta o modelo configurado ou a sequência padrão."""
    ensure_configured()
    if provider() == "fake":
        return fake_llm.image()

    from google.genai import types

    configured = get_settings().image_model
    models = (configured,) if configured else DEFAULT_IMAGE_MODELS
    last_error: Exception | None = None
    for model in models:
        try:
            response = await _gemini().aio.models.generate_content(
                model=model,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio="16:9"),
                ),
            )
            for part in response.candidates[0].content.parts:
                if part.inline_data is not None:
                    return part.inline_data.data
            last_error = LLMError("resposta sem imagem")
        except Exception as exc:
            last_error = exc
            logger.warning("Imagem com %s: %s", model, type(exc).__name__)
    raise LLMError(
        f"Não foi possível gerar a imagem ({type(last_error).__name__}). "
        "Confira a cota e a cobrança da sua conta no Google AI."
    )
