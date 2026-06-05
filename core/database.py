from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from core.config import settings
from core.logging_config import get_logger

log = get_logger(__name__)


class Base(DeclarativeBase):
    pass


def create_engine() -> AsyncEngine:
    connect_args: dict = {}
    if settings.database_url.startswith("sqlite"):
        connect_args["timeout"] = 30
    return create_async_engine(
        settings.database_url,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
        pool_recycle=3600,
        echo=settings.app_debug,
        connect_args=connect_args,
    )


engine: AsyncEngine = create_engine()

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Async context manager for database sessions with automatic rollback on error."""
    session = AsyncSessionLocal()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency (also usable standalone)."""
    async with get_db_session() as session:
        yield session


async def init_db() -> None:
    """Create all tables. Used in tests and first-run setup."""
    import core.models  # noqa: F401 — registers all models in Base.metadata
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if settings.database_url.startswith("sqlite"):
            await conn.run_sync(_sqlite_add_missing_columns)
    log.info("database.initialized")


def _sqlite_add_missing_columns(sync_conn) -> None:
    import sqlalchemy as sa

    insp = sa.inspect(sync_conn)
    if not insp.has_table("companies"):
        return
    cols = {c["name"] for c in insp.get_columns("companies")}
    if "intel_data" not in cols:
        sync_conn.execute(sa.text("ALTER TABLE companies ADD COLUMN intel_data JSON"))
        sync_conn.commit()


async def dispose_engine() -> None:
    await engine.dispose()
    log.info("database.engine_disposed")
