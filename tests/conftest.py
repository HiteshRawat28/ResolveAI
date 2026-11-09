import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://resolveai_app:resolveai-app-local-only@postgres:5432/resolveai",
)
os.environ.setdefault(
    "MIGRATION_DATABASE_URL",
    "postgresql+asyncpg://resolveai:resolveai-local-only@postgres:5432/resolveai",
)
