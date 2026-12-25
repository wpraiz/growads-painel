"""
Imagens guardadas em disco (quando não há Supabase).

Sem login, porque a tag <img> do painel não manda cabeçalho; o nome tem um sufixo
aleatório e só o formato gerado pela própria API é aceito.
"""

from fastapi import APIRouter
from fastapi.responses import FileResponse

from core.errors import api_error
from services.storage import FILE_NAME_PATTERN, uploads_dir

router = APIRouter(prefix="/api/v1/files", tags=["files"])


@router.get("/{name}")
async def get_file(name: str):
    if FILE_NAME_PATTERN.fullmatch(name):
        path = uploads_dir() / name
        if path.is_file() and not path.is_symlink():
            return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})
    raise api_error(404, "FILE_NOT_FOUND", "Arquivo não encontrado.")
