"""Registro das etapas dos agentes: log estruturado e, quando pedido, a tabela de auditoria."""

import logging
from typing import Any

from core.logs import emit
from db import get_session
from models import AuditLog

logger = logging.getLogger(__name__)


async def log_operation(
    firebase_uid: str,
    operation_type: str,
    agent_id: str = "system",
    status: str = "success",
    credits_deducted: int = 0,
    tokens_consumed: int = 0,
    duration_ms: int = 0,
    metadata: dict[str, Any] | None = None,
    tenant_id: str = "default",
) -> None:
    """Grava uma operação de IA na tabela de auditoria."""
    try:
        async with get_session() as session:
            session.add(
                AuditLog(
                    firebase_uid=firebase_uid,
                    operation_type=operation_type,
                    agent_id=agent_id,
                    status=status,
                    credits_deducted=credits_deducted,
                    tokens_consumed=tokens_consumed,
                    duration_ms=duration_ms,
                    metadata_json=metadata or {},
                    tenant_id=tenant_id,
                )
            )
    except Exception as exc:
        logger.error("Não foi possível gravar a auditoria: %s", type(exc).__name__)


async def log_agent_event(agent_name: str, event_type: str, description: str) -> None:
    emit(agent_name, event_type.upper(), description)


async def report_agent_error(agent_name: str, error_msg: str, fatal: bool = False) -> None:
    emit(agent_name, "ERROR", error_msg, {"fatal": fatal} if fatal else None)
