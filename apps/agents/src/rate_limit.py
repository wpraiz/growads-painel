"""
Limite geral de requisições (`RATE_LIMIT_DEFAULT`), por endereço de origem.

A contagem é uma só por origem, somando todas as rotas: não depende de achar a
rota do pedido e trocar de endereço, token ou id no caminho não zera nada.
O limite de tentativas de senha é outro e fica em `core/security.py`.
"""

import math
import time
from functools import lru_cache

from limits import RateLimitItem, parse_many
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from starlette.responses import JSONResponse

from core.config import get_settings


@lru_cache(maxsize=8)
def parse_rules(text: str) -> tuple[RateLimitItem, ...]:
    """`240/minute` ou `10/second;1000/hour`. Levanta `ValueError` no que não entende."""
    return tuple(parse_many(text))


class GeneralLimit:
    def __init__(self) -> None:
        self._storage = MemoryStorage()
        self._window = FixedWindowRateLimiter(self._storage)

    def reset(self) -> None:
        self._storage.reset()

    def wait_for(self, origin: str) -> int:
        """Conta o pedido. Devolve 0 se cabe no limite, ou os segundos que faltam."""
        for rule in parse_rules(get_settings().rate_limit_default):
            if not self._window.hit(rule, origin):
                reset = self._window.get_window_stats(rule, origin).reset_time
                return max(1, math.ceil(reset - time.time()))
        return 0


limiter = GeneralLimit()


class RateLimitMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            client = scope.get("client")
            wait = limiter.wait_for(client[0] if client else "desconhecido")
            if wait:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": {
                        "code": "RATE_LIMITED",
                        "error": f"Muitos pedidos em pouco tempo. Espere {wait} segundo(s) e tente de novo.",
                    }},
                    headers={"Retry-After": str(wait)},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
