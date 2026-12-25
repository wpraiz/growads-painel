"""
Log estruturado: uma linha JSON por evento, na saída de erro padrão.

Os agentes usam `agent_log` para registrar começo, decisão, resultado e erro de cada etapa.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any

_logger = logging.getLogger("growads.agents")


def setup_logging(level: str = "INFO") -> None:
    """Configura a saída uma única vez, sem repetir as linhas no log raiz."""
    if not _logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        _logger.addHandler(handler)
        _logger.propagate = False
    _logger.setLevel(level.upper() if level.upper() in logging.getLevelNamesMapping() else "INFO")


def emit(agent: str, event_type: str, message: str, metadata: dict[str, Any] | None = None) -> None:
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "agent": agent,
        "event": event_type,
        "message": message,
    }
    if metadata:
        record["metadata"] = metadata
    level = logging.ERROR if event_type == "ERROR" else logging.INFO
    _logger.log(level, json.dumps(record, ensure_ascii=False, default=str))


class AgentLog:
    async def log_event(
        self, agent: str, event_type: str, message: str, metadata: dict[str, Any] | None = None
    ) -> None:
        emit(agent, event_type, message, metadata)

    async def node_start(self, agent: str, context: str = "") -> None:
        emit(agent, "START", context)

    async def node_success(self, agent: str, result: str = "") -> None:
        emit(agent, "SUCCESS", result)

    async def node_error(self, agent: str, error: str = "") -> None:
        emit(agent, "ERROR", error)

    async def track_token_usage(
        self, agent: str, prompt_tokens: int, completion_tokens: int, model: str
    ) -> None:
        emit(
            agent,
            "TOKEN_USAGE",
            f"{model}: {prompt_tokens}+{completion_tokens} tokens",
            {"model": model, "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        )


agent_log = AgentLog()
