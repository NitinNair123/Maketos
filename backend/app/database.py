from collections.abc import AsyncGenerator
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.config import settings
from app.models.base import Base  # noqa: F401 (re-exported for backwards compatibility)


is_sqlite = settings.database_url.startswith("sqlite")
connect_args = {"check_same_thread": False, "timeout": 15} if is_sqlite else {}

engine = create_async_engine(
    settings.database_url,
    echo=False,
    connect_args=connect_args,
)

if is_sqlite:
    @event.listens_for(engine.sync_engine, "connect")
    def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def _migrate_sqlite_columns(conn) -> None:
    """Idempotently add auth/quota columns to existing SQLite databases."""
    user_columns = {
        "username": "VARCHAR(64)",
        "email": "VARCHAR(255)",
        "password_hash": "VARCHAR(255)",
        "auth_provider": "VARCHAR(32) DEFAULT 'local'",
        "access_tier": "VARCHAR(32) DEFAULT 'limited'",
        "is_active": "BOOLEAN DEFAULT 1",
        "private_coaching": "BOOLEAN",
        "token_version": "INTEGER DEFAULT 1",
        "daily_session_limit": "INTEGER",
        "daily_turn_limit": "INTEGER",
        "daily_tts_char_limit": "INTEGER",
        "daily_translate_limit": "INTEGER",
        "max_custom_products": "INTEGER",
        "sarvam_credit_limit": "FLOAT",
        "sarvam_credits_reset_at": "DATETIME",
        "last_login_at": "DATETIME",
    }
    res = await conn.execute(text("PRAGMA table_info(users)"))
    existing_user_cols = {row[1] for row in res.fetchall()}
    for col_name, col_def in user_columns.items():
        if col_name not in existing_user_cols:
            await conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}"))

    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users(username)"))
    await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users(email)"))
    await conn.execute(
        text("UPDATE users SET sarvam_credit_limit = 100.0 WHERE access_tier = 'limited' AND sarvam_credit_limit IS NULL")
    )

    ledger_res = await conn.execute(text("PRAGMA table_info(credit_usage_ledger)"))
    existing_ledger_cols = {row[1] for row in ledger_res.fetchall()}
    if "user_id" not in existing_ledger_cols:
        await conn.execute(text("ALTER TABLE credit_usage_ledger ADD COLUMN user_id VARCHAR(36)"))
    await conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_credit_usage_ledger_user_id ON credit_usage_ledger(user_id)")
    )
    # Composite indexes for high-frequency quota, debrief, skill progression, and turn queries
    await conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_ledger_user_prov_unit_created "
            "ON credit_usage_ledger(user_id, provider, unit_type, created_at)"
        )
    )
    await conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_ledger_session ON credit_usage_ledger(session_id)")
    )
    await conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_sessions_user_status_ended "
            "ON simulation_sessions(user_id, status, ended_at)"
        )
    )
    await conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_turns_session_idx ON session_turns(session_id, turn_index)")
    )


async def init_db() -> None:
    from app.models import entities  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if is_sqlite:
            await _migrate_sqlite_columns(conn)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
