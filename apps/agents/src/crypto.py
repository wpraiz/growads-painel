"""
Cifra (Fernet) das senhas de aplicativo do WordPress antes de irem para o banco.

A chave vem de `FERNET_SECRET_KEY`. Sem ela a API não guarda credencial nenhuma.
"""

from cryptography.fernet import Fernet, InvalidToken

from core.config import get_settings
from core.errors import NotConfigured

_HOW_TO = (
    "Gere uma chave com: python -c \"from cryptography.fernet import Fernet; "
    "print(Fernet.generate_key().decode())\" e defina FERNET_SECRET_KEY antes de subir a API."
)


def _get_fernet() -> Fernet:
    key = get_settings().fernet_secret_key.strip()
    if not key:
        raise NotConfigured(
            "FERNET_NOT_CONFIGURED",
            f"Não dá para guardar a senha do WordPress sem uma chave de cifra. {_HOW_TO}",
        )
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        raise NotConfigured("FERNET_NOT_CONFIGURED", f"FERNET_SECRET_KEY não é uma chave válida. {_HOW_TO}")


def ensure_configured() -> None:
    _get_fernet()


def encrypt(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken:
        raise ValueError("Não foi possível decifrar: a chave mudou ou o dado está corrompido.")
