"""Control de procesos de contratación pública (fases preparatoria y precontractual).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""
from alembic import op
from app.core import esquema_mariadb
from app.models import ProcesoContratacion, ProcesoDocumento, ProcesoEtapa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_TABLAS = ("proceso_documento", "proceso_etapa", "proceso_contratacion")


def upgrade() -> None:
    conn = op.get_bind()
    for modelo in (ProcesoContratacion, ProcesoEtapa, ProcesoDocumento):
        modelo.__table__.create(conn, checkfirst=True)  # 0001 ya las crea en bases nuevas
    esquema_mariadb.aplicar(conn)  # idempotente: versionado por sistema de las tablas nuevas


def downgrade() -> None:
    mariadb = op.get_bind().dialect.name in ("mysql", "mariadb")
    for tabla in _TABLAS:
        if mariadb:
            op.execute(f"ALTER TABLE {tabla} DROP SYSTEM VERSIONING")
        op.drop_table(tabla)
