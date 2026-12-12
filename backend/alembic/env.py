"""Entorno de Alembic: la URL sale de GT_DATABASE_URL."""
from alembic import context

from app import models  # noqa: F401  registra las tablas
from app.db import Base, get_engine

target_metadata = Base.metadata


def run_migrations_online() -> None:
    with get_engine().connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
