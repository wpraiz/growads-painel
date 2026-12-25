"""
Eventos de produto no PostHog, só quando `POSTHOG_API_KEY` está definida.
Sem a chave nada é importado nem enviado.
"""

import logging

from core.config import get_settings

logger = logging.getLogger(__name__)


class _Analytics:
    def __init__(self):
        self._client = None

    def _get(self):
        settings = get_settings()
        if not settings.posthog_api_key:
            return None
        if self._client is None:
            from posthog import Posthog

            self._client = Posthog(project_api_key=settings.posthog_api_key, host=settings.posthog_host)
        return self._client

    def capture(self, **event) -> None:
        try:
            client = self._get()
            if client:
                client.capture(**event)
        except Exception as exc:  # análise de produto nunca derruba a requisição
            logger.warning("PostHog não recebeu o evento: %s", type(exc).__name__)

    def shutdown(self) -> None:
        if self._client:
            self._client.shutdown()


posthog_client = _Analytics()
