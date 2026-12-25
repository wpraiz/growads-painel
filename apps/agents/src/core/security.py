"""
Senha, segredo de sessão, token assinado e limite de tentativas do modo local.

Tudo com a biblioteca padrão: scrypt para senha e HMAC-SHA256 para o token.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from core.config import Settings, get_settings

# scrypt: N=2^15, r=8, p=3 (cerca de 32 MiB por conta). Uma das configurações
# equivalentes da recomendação da OWASP para armazenamento de senha.
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**15, 8, 3
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_MIN_SECRET_LENGTH = 32
_SECRET_FILE = "auth_secret"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


# ─── Senha ──────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM, dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = hashlib.scrypt(
            password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
            maxmem=_SCRYPT_MAXMEM, dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# ─── Segredo de sessão ──────────────────────────────────────────

class AuthConfigError(RuntimeError):
    pass


def get_auth_secret(settings: Settings | None = None) -> bytes:
    """
    Produção exige `AUTH_SECRET`. Em desenvolvimento, sem a variável, o segredo é
    gerado uma vez e guardado em `DATA_DIR/auth_secret` com permissão 600.
    """
    settings = settings or get_settings()
    if settings.auth_secret:
        if len(settings.auth_secret) < _MIN_SECRET_LENGTH:
            raise AuthConfigError(f"AUTH_SECRET precisa ter pelo menos {_MIN_SECRET_LENGTH} caracteres.")
        return settings.auth_secret.encode()
    if settings.is_production:
        raise AuthConfigError("Em produção defina AUTH_SECRET (32 caracteres ou mais, aleatórios).")

    directory = settings.data_path
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / _SECRET_FILE
    if not path.exists():
        # Escreve num temporário já fechado para os outros e publica com link:
        # quem chegar ao mesmo tempo lê o arquivo inteiro ou cria o seu e perde o link.
        temp = directory / f".{_SECRET_FILE}.{secrets.token_hex(8)}"
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(secrets.token_urlsafe(48))
        try:
            os.link(temp, path)
        except FileExistsError:
            pass
        finally:
            temp.unlink()
    if path.stat().st_mode & 0o077:
        path.chmod(0o600)
    value = path.read_text().strip()
    if len(value) < _MIN_SECRET_LENGTH:
        raise AuthConfigError(f"O arquivo {path} está incompleto. Apague-o para gerar outro.")
    return value.encode()


# ─── Token de sessão ────────────────────────────────────────────

_TOKEN_PREFIX = "v1"


def _sign(payload: str) -> str:
    message = f"{_TOKEN_PREFIX}.{payload}".encode()
    return _b64(hmac.new(get_auth_secret(), message, hashlib.sha256).digest())


def sign_token(user_id: str, session_id: str, expires_at: int) -> str:
    body = {"sub": user_id, "sid": session_id, "exp": expires_at}
    payload = _b64(json.dumps(body, separators=(",", ":")).encode())
    return f"{_TOKEN_PREFIX}.{payload}.{_sign(payload)}"


def read_token(token: str) -> dict | None:
    """Devolve o conteúdo do token se a assinatura confere e ele não venceu."""
    if not token or len(token) > 1024 or not token.isascii():
        return None
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != _TOKEN_PREFIX:
        return None
    if not hmac.compare_digest(_sign(parts[1]), parts[2]):
        return None
    try:
        body = json.loads(_unb64(parts[1]))
        if int(body["exp"]) <= time.time():
            return None
        return {"sub": str(body["sub"]), "sid": str(body["sid"]), "exp": int(body["exp"])}
    except (ValueError, KeyError, TypeError):
        return None


# ─── Limite de tentativas ───────────────────────────────────────

class AttemptLimiter:
    """
    Janela deslizante em memória. A tentativa é reservada antes de conferir a senha,
    para que pedidos em paralelo não passem todos pela mesma contagem.
    """

    def __init__(self, window_seconds: int = 900, max_keys: int = 20_000):
        self.window = window_seconds
        self.max_keys = max_keys
        self._hits: dict[tuple, list[float]] = {}

    def _recent(self, key: tuple, now: float) -> list[float]:
        return [t for t in self._hits.get(key, []) if now - t < self.window]

    def reserve(self, limits: list[tuple[tuple, int]]) -> int:
        """Reserva uma tentativa em cada chave. Devolve 0 ou os segundos de espera."""
        now = time.monotonic()
        wait = 0
        for key, limit in limits:
            recent = self._recent(key, now)
            if len(recent) >= limit:
                wait = max(wait, int(self.window - (now - recent[0])) + 1)
        if wait:
            return wait
        for key, _ in limits:
            self._hits[key] = [*self._recent(key, now), now]
        while len(self._hits) > self.max_keys:
            self._hits.pop(next(iter(self._hits)))
        return 0

    def release(self, key: tuple) -> None:
        """Devolve a última reserva (a tentativa deu certo)."""
        if self._hits.get(key):
            self._hits[key].pop()

    def clear(self, key: tuple) -> None:
        self._hits.pop(key, None)

    def reset(self) -> None:
        self._hits.clear()


attempts = AttemptLimiter()
