from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import Field

from app.schemas.comun import Esquema


class ProcesoIn(Esquema):
    client_uuid: str | None = Field(default=None, max_length=36)
    objeto: str = Field(min_length=10, max_length=500)
    tipo_objeto: str = Field(pattern="^(BIEN|SERVICIO|OBRA|CONSULTORIA)$")
    procedimiento: str = Field(max_length=30)
    categoria_especial: int | None = Field(default=None, ge=1, le=9)
    cpc: str | None = Field(default=None, max_length=20)
    presupuesto_referencial: Decimal | None = Field(default=None, ge=0, le=Decimal("9999999999.99"), decimal_places=2)
    anio: int | None = Field(default=None, ge=2020, le=2100)
    unidad_requirente: str = Field(min_length=3, max_length=160)
    responsable_id: int | None = None
    codigo_portal: str | None = Field(default=None, max_length=60)


class ProcesoCambio(Esquema):
    codigo_portal: str | None = Field(default=None, max_length=60)
    cpc: str | None = Field(default=None, max_length=20)
    unidad_requirente: str | None = Field(default=None, min_length=3, max_length=160)
    responsable_id: int | None = None
    presupuesto_referencial: Decimal | None = Field(default=None, ge=0, le=Decimal("9999999999.99"), decimal_places=2)


class DocumentoCarga(Esquema):
    archivo_id: int
    referencia: str | None = Field(default=None, max_length=120)
    fecha_documento: date | None = None
    observacion: str | None = Field(default=None, max_length=2000)


class DocumentoRevision(Esquema):
    decision: str = Field(pattern="^(APROBADO|OBSERVADO)$")
    comentario: str | None = Field(default=None, max_length=2000)


class NoAplica(Esquema):
    motivo: str = Field(min_length=5, max_length=2000)


class Cronograma(Esquema):
    fechas: dict[str, date | None] = Field(max_length=30)


class Reclamo(Esquema):
    activo: bool
    detalle: str | None = Field(default=None, max_length=2000)


class Cierre(Esquema):
    resultado: str = Field(pattern="^(ADJUDICADO|DESIERTO|CANCELADO|ARCHIVADO)$")
    motivo: str | None = Field(default=None, max_length=4000)
    resolucion_archivo_id: int | None = None
    adjudicatario_nombre: str | None = Field(default=None, max_length=200)
    adjudicatario_ruc: str | None = Field(default=None, max_length=13)
    monto_adjudicado: Decimal | None = Field(default=None, gt=0, le=Decimal("9999999999.99"), decimal_places=2)
