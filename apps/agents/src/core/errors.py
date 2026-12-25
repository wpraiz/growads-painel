"""Erros da API com resposta limpa: `{"detail": {"code": ..., "error": ...}}`."""

from fastapi import HTTPException


def api_error(status: int, code: str, message: str, headers: dict | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "error": message}, headers=headers)


class NotConfigured(Exception):
    """Função que depende de algo que não foi configurado. Vira resposta 503."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
