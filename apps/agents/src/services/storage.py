"""
Guarda das imagens geradas.

Com `SUPABASE_URL` e `SUPABASE_SERVICE_KEY`, vai para o Supabase Storage.
Sem eles, grava em `DATA_DIR/uploads` e a API serve em `/api/v1/files/<nome>`.
"""

import logging
import re
import secrets
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from core.config import get_settings

logger = logging.getLogger(__name__)

_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
# Nome que a rota de arquivos aceita: sem barra, sem ponto no começo.
FILE_NAME_PATTERN = re.compile(r"[a-z0-9-]{1,96}\.(png|jpg|webp)")


def uses_supabase() -> bool:
    settings = get_settings()
    return bool(settings.supabase_url and settings.supabase_service_key)


def uploads_dir() -> Path:
    return get_settings().data_path / "uploads"


def _safe_name(filename: str, mime_type: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", Path(filename).stem.lower()).strip("-")[:60] or "imagem"
    # O sufixo aleatório impede adivinhar o endereço de outro arquivo.
    return f"{stem}-{secrets.token_hex(8)}.{_EXTENSIONS.get(mime_type, 'png')}"


async def upload_image(
    image_bytes: bytes, filename: str, folder: str = "featured", mime_type: str = "image/png"
) -> str:
    """Devolve a URL da imagem guardada."""
    name = _safe_name(filename, mime_type)
    settings = get_settings()
    if not uses_supabase():
        directory = uploads_dir()
        directory.mkdir(parents=True, exist_ok=True)
        (directory / name).write_bytes(image_bytes)
        return f"{settings.api_base_url.rstrip('/')}/api/v1/files/{name}"

    url, key, bucket = settings.supabase_url.rstrip("/"), settings.supabase_service_key, settings.supabase_storage_bucket
    auth = {"Authorization": f"Bearer {key}", "apikey": key}
    now = datetime.now()
    path = f"{folder}/{now.year}/{now.month:02d}/{name}"
    async with httpx.AsyncClient(timeout=60.0) as client:
        check = await client.get(f"{url}/storage/v1/bucket/{bucket}", headers=auth)
        if check.status_code != 200:
            await client.post(
                f"{url}/storage/v1/bucket", headers=auth,
                json={"id": bucket, "name": bucket, "public": True},
            )
        response = await client.post(
            f"{url}/storage/v1/object/{bucket}/{path}",
            content=image_bytes,
            headers={**auth, "Content-Type": mime_type, "x-upsert": "true"},
        )
    if response.status_code not in (200, 201):
        logger.error("Supabase recusou o envio: %s", response.status_code)
        raise ValueError(f"O Supabase recusou o envio da imagem ({response.status_code}).")
    return f"{url}/storage/v1/object/public/{bucket}/{path}"


async def read_stored_image(url: str) -> tuple[bytes, str] | None:
    """
    `(bytes, nome)` de uma imagem que esta API guardou, ou `None`. Só o que ela
    mesma gravou: o arquivo em disco ou o balde do Supabase configurado.
    """
    name = urlsplit(url).path.rsplit("/", 1)[-1]
    if not FILE_NAME_PATTERN.fullmatch(name):
        return None
    if urlsplit(url).path.endswith(f"/api/v1/files/{name}"):
        path = uploads_dir() / name
        return (path.read_bytes(), name) if path.is_file() and not path.is_symlink() else None
    if not uses_supabase():
        return None
    settings = get_settings()
    prefix = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/public/{settings.supabase_storage_bucket}/"
    if not url.startswith(prefix) or ".." in url:
        return None
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url)
    except httpx.HTTPError:
        return None
    return (response.content, name) if response.status_code == 200 else None
