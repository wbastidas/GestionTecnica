"""Catálogo de pérdidas máximas NTE INEN 2114/2115 (versionado por sistema).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""
from alembic import op
from app.core import esquema_mariadb
from app.models import CatalogoPerdidas

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    CatalogoPerdidas.__table__.create(conn, checkfirst=True)  # 0001 ya la crea en bases nuevas
    esquema_mariadb.aplicar(conn)  # idempotente: agrega el versionado de la tabla nueva


def downgrade() -> None:
    if op.get_bind().dialect.name in ("mysql", "mariadb"):
        op.execute("ALTER TABLE catalogo_perdidas DROP SYSTEM VERSIONING")
    op.drop_table("catalogo_perdidas")
