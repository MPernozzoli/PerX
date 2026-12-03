"""
Database configuration and session management.

Three independent connection pools protect latency-critical work from slow
work. Everything shares one Postgres, but never one SQLAlchemy pool:

* ``engine`` / ``AsyncSessionLocal``            - normal API requests.
* ``realtime_engine`` / ``RealtimeSessionLocal`` - LiveKit/SIP webhooks, call
  routing and call actions. Tiny, fast-failing, short statement timeout.
* ``background_engine`` / ``BackgroundSessionLocal`` - Gmail sync and the other
  periodic runtimes. Allowed to be slow, may queue for a connection, but can
  never take a slot from the other two pools.

Every connection also carries server-side guards (statement_timeout,
lock_timeout, idle_in_transaction_session_timeout) so a stuck client can never
hold row locks indefinitely.
"""
import logging
import time
from contextlib import asynccontextmanager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from app.core.config import settings

logger = logging.getLogger("perx.db.pool")


def _is_postgres(url: str) -> bool:
    return url.startswith("postgresql")


def _behind_pooler(url: str) -> bool:
    """PgBouncer/Supavisor (transaction mode) reject most startup parameters."""
    return "pooler." in url or ":6543" in url


def _server_settings(app_name: str, statement_timeout_ms: int, url: str = "") -> dict[str, str]:
    values = {"application_name": f"perx-{app_name}"[:60]}
    if _behind_pooler(url) or not settings.DB_SERVER_SETTINGS_ENABLED:
        return values
    if statement_timeout_ms > 0:
        values["statement_timeout"] = str(statement_timeout_ms)
    if settings.DB_LOCK_TIMEOUT_MS > 0:
        values["lock_timeout"] = str(settings.DB_LOCK_TIMEOUT_MS)
    if settings.DB_IDLE_IN_TRANSACTION_TIMEOUT_MS > 0:
        values["idle_in_transaction_session_timeout"] = str(settings.DB_IDLE_IN_TRANSACTION_TIMEOUT_MS)
    return values


def build_engine(
    name: str,
    *,
    url: str | None = None,
    pool_size: int,
    max_overflow: int,
    pool_timeout: float,
    statement_timeout_ms: int,
):
    """Create a pooled async engine with timeouts and pool observability."""
    url = url or settings.DATABASE_URL
    kwargs: dict = {"echo": settings.DEBUG, "future": True}
    if _is_postgres(url):
        kwargs.update(
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=pool_timeout,
            pool_recycle=settings.DB_POOL_RECYCLE_SECONDS,
            pool_pre_ping=True,
            connect_args={"server_settings": _server_settings(name, statement_timeout_ms, url)},
        )
    created = create_async_engine(url, **kwargs)
    _instrument_pool(created, name)
    return created


def _instrument_pool(async_engine, name: str) -> None:
    """Log slow checkouts and connections that stay out of the pool too long."""
    sync_engine = async_engine.sync_engine

    @event.listens_for(sync_engine, "checkout")
    def _on_checkout(dbapi_conn, record, proxy):  # pragma: no cover - exercised via integration
        record.info["perx_checkout_at"] = time.monotonic()

    @event.listens_for(sync_engine, "checkin")
    def _on_checkin(dbapi_conn, record):  # pragma: no cover
        started = record.info.pop("perx_checkout_at", None)
        if started is None:
            return
        held = time.monotonic() - started
        if held > 10:
            logger.warning(
                "perx.db.pool %s connection held %.1fs (%s)", name, held, pool_status(async_engine)
            )


def pool_status(async_engine) -> dict[str, int | str]:
    pool = async_engine.sync_engine.pool
    try:
        return {
            "size": pool.size(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow(),
            "checked_in": pool.checkedin(),
        }
    except AttributeError:  # NullPool/StaticPool in tests
        return {"pool": type(pool).__name__}


def all_pool_status() -> dict[str, dict]:
    return {
        "api": pool_status(engine),
        "realtime": pool_status(realtime_engine),
        "background": pool_status(background_engine),
    }


engine = build_engine(
    "api",
    pool_size=settings.DB_API_POOL_SIZE,
    max_overflow=settings.DB_API_MAX_OVERFLOW,
    pool_timeout=settings.DB_API_POOL_TIMEOUT,
    statement_timeout_ms=settings.DB_API_STATEMENT_TIMEOUT_MS,
)
realtime_engine = build_engine(
    "realtime",
    pool_size=settings.DB_REALTIME_POOL_SIZE,
    max_overflow=settings.DB_REALTIME_MAX_OVERFLOW,
    pool_timeout=settings.DB_REALTIME_POOL_TIMEOUT,
    statement_timeout_ms=settings.DB_REALTIME_STATEMENT_TIMEOUT_MS,
)
background_engine = build_engine(
    "background",
    pool_size=settings.DB_BACKGROUND_POOL_SIZE,
    max_overflow=settings.DB_BACKGROUND_MAX_OVERFLOW,
    pool_timeout=settings.DB_BACKGROUND_POOL_TIMEOUT,
    statement_timeout_ms=settings.DB_BACKGROUND_STATEMENT_TIMEOUT_MS,
)


def _factory(bind) -> async_sessionmaker:
    return async_sessionmaker(
        bind, class_=AsyncSession, expire_on_commit=False, autocommit=False, autoflush=False
    )


AsyncSessionLocal = _factory(engine)
RealtimeSessionLocal = _factory(realtime_engine)
BackgroundSessionLocal = _factory(background_engine)

# Base class for models
Base = declarative_base()


async def _session_scope(factory):
    async with factory() as session:
        try:
            yield session
        finally:
            # close() also covers task cancellation: it rolls back and returns
            # the connection. Shield so a cancelled request cannot leak it.
            await _safe_close(session)


async def _safe_close(session: AsyncSession) -> None:
    import asyncio

    try:
        await asyncio.shield(session.close())
    except Exception:  # pragma: no cover - connection already broken
        logger.exception("perx.db.pool session close failed")


# Dependency for getting DB session
async def get_db() -> AsyncSession:
    async for session in _session_scope(AsyncSessionLocal):
        yield session


async def get_realtime_db() -> AsyncSession:
    """Session from the isolated real-time pool (LiveKit webhooks, call actions)."""
    async for session in _session_scope(RealtimeSessionLocal):
        yield session


@asynccontextmanager
async def get_db_context() -> AsyncSession:
    """Context manager for DB sessions outside of FastAPI dependency injection (e.g. SSE auth)."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await _safe_close(session)


@asynccontextmanager
async def background_session() -> AsyncSession:
    """Session for long-running workers; never competes with API or call traffic."""
    async with BackgroundSessionLocal() as session:
        try:
            yield session
        finally:
            await _safe_close(session)
