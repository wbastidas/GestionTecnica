"""Índices para muchos usuarios concurrentes (encontrados con la prueba de carga de 400 usuarios).

- mensaje_crudo (usuario_id, id): «Mis reportes» del guardia recorría toda la tabla.
- incidente: búsqueda de reportes repetidos y de falla mayor por cliente, por alimentador y por estado reciente.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13
"""
import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

INDICES = [
    ("ix_mensaje_crudo_usuario", "mensaje_crudo", ["usuario_id", "id"]),
    ("ix_incidente_cliente", "incidente", ["cliente_id", "ultimo_reporte_en"]),
    ("ix_incidente_estado_ultimo", "incidente", ["estado", "ultimo_reporte_en"]),
    ("ix_incidente_alimentador_estado", "incidente", ["alimentador_id", "estado", "ultimo_reporte_en"]),
]


def _existentes(tabla: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(tabla)}


def upgrade() -> None:
    for nombre, tabla, columnas in INDICES:
        if nombre not in _existentes(tabla):  # 0001 ya los crea en bases nuevas (usa los modelos actuales)
            op.create_index(nombre, tabla, columnas)
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ANALYZE")  # estadísticas para que el planificador elija los índices nuevos


def downgrade() -> None:
    for nombre, tabla, _ in INDICES:
        if nombre in _existentes(tabla):
            op.drop_index(nombre, table_name=tabla)
