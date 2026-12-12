"""Esquema inicial: todas las tablas, versionado de sistema, solo agregar y columnas espaciales.

Revision ID: 0001
Revises:
Create Date: 2026-12-12
"""
from alembic import op

from app.core import esquema_mariadb
from app.db import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    Base.metadata.create_all(conn)
    esquema_mariadb.aplicar(conn)


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
