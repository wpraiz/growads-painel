"""
Conexão com o banco (SQLAlchemy 2, assíncrono).

Padrão: SQLite em `DATA_DIR/growads.db`. PostgreSQL com
`DATABASE_URL=postgresql+asyncpg://...` ou pelas variáveis `DB_*`.
"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy import URL, event, make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.config import get_settings

logger = logging.getLogger(__name__)


def build_database_url() -> str:
    settings = get_settings()
    if settings.database_url:
        # Endereço sem driver (como os provedores entregam) usa o asyncpg.
        scheme, separator, rest = settings.database_url.partition("://")
        if scheme in ("postgres", "postgresql"):
            return f"postgresql+asyncpg{separator}{rest}"
        return settings.database_url
    if settings.db_host:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=settings.db_user,
            password=settings.db_password,
            host=settings.db_host,
            port=settings.db_port,
            database=settings.db_name,
            query={"ssl": "require"} if settings.db_ssl else {},
        ).render_as_string(hide_password=False)
    return f"sqlite+aiosqlite:///{settings.data_path / 'growads.db'}"


def _make_private(path: Path) -> None:
    """O banco guarda e-mail, sessões e credencial cifrada: só o dono da máquina lê."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        if path.parent.resolve() == get_settings().data_path.resolve():
            path.parent.chmod(0o700)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
        path.chmod(0o600)
    except OSError as exc:
        logger.warning("Permissão do banco não ajustada (%s)", type(exc).__name__)


DATABASE_URL = build_database_url()
_url = make_url(DATABASE_URL)
_is_sqlite = _url.get_backend_name() == "sqlite"

engine_kwargs: dict = {"echo": False}

if _is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    if _url.database in (None, "", ":memory:"):
        # Banco só em memória precisa de uma conexão única.
        from sqlalchemy.pool import StaticPool

        engine_kwargs["poolclass"] = StaticPool
    else:
        _make_private(Path(_url.database))
else:
    engine_kwargs.update(pool_size=5, max_overflow=10, pool_pre_ping=True)
    if "pooler.supabase.com" in DATABASE_URL or get_settings().db_pooler:
        engine_kwargs["connect_args"] = {"prepared_statement_cache_size": 0}

engine = create_async_engine(DATABASE_URL, **engine_kwargs)

if _is_sqlite:

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def is_sqlite() -> bool:
    return _is_sqlite


async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@asynccontextmanager
async def get_session():
    """Sessão com commit no fim e rollback em caso de erro."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session_dep():
    """Dependência do FastAPI. Use com `scope="function"` para o commit vir antes da resposta."""
    async with get_session() as session:
        yield session


async def init_db() -> bool:
    """Cria as tabelas que faltam. Sem banco, a API sobe e a saúde fica `degraded`."""
    try:
        if not _is_sqlite:
            async with engine.begin() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        from models import Base

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Banco pronto (%s)", "SQLite" if _is_sqlite else "PostgreSQL")
        return True
    except Exception as exc:
        logger.error(
            "Banco indisponível (%s). Confira DATABASE_URL; rotas que usam o banco vão responder erro.",
            type(exc).__name__,
        )
        return False


async def close_db() -> None:
    await engine.dispose()
