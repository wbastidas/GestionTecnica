from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from app.schemas.comun import Esquema, FotoRef
from app.schemas.transformadores import Mediciones, Protecciones


class MaterialReporteIn(Esquema):
    material_codigo: str
    tipo: str = Field(pattern="^(RETIRADO|REUTILIZADO|NUEVO)$")
    cantidad: float = Field(gt=0, le=100000)
    transformador_serie: str | None = None


class ActividadIn(Esquema):
    ot_id: int | None = None
    actividad_codigo: str
    detalle: str | None = Field(default=None, max_length=4000)
    hora_inicio: datetime
    hora_fin: datetime | None = None
    direccion: str | None = Field(default=None, max_length=300)
    tramite: str | None = Field(default=None, max_length=60)
    incidente_id: int | None = None
    poste_codigo: str | None = Field(default=None, max_length=40)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    gps_precision_m: float | None = Field(default=None, ge=0)
    materiales: list[MaterialReporteIn] = []
    fotos: list[int] = []
    # Si la actividad es instalación, retiro o cambio de transformador
    transformador_instalado_serie: str | None = None
    transformador_retirado_serie: str | None = None
    estructura_codigo: str | None = None
    declarar_banco: bool = False
    protecciones: Protecciones | None = None
    mediciones: Mediciones | None = None
    fotos_evento: list[FotoRef] = []
    fotos_retiro: list[FotoRef] = []


class ReporteIn(Esquema):
    client_uuid: str | None = Field(default=None, min_length=36, max_length=36)
    fecha: date
    cuadrilla_id: int
    jefe_guardia_id: int
    liniero1_id: int | None = None
    liniero2_id: int | None = None
    hora_inicio: datetime | None = None
    hora_fin: datetime | None = None
    actividades: list[ActividadIn] = []
    firma_archivo_id: int | None = None


class DecisionReporte(Esquema):
    decision: str = Field(pattern="^(REVISADO|APROBADO|DEVUELTO)$")
    observacion: str | None = Field(default=None, max_length=2000)


class InspeccionIn(Esquema):
    tipo: str = Field(pattern="^(INSPECCION|ACOMPANAMIENTO|INVESTIGACION)$")
    fecha_inicio: datetime
    fecha_fin: datetime | None = None
    ot_id: int | None = None
    incidente_id: int | None = None
    lista_verificacion: dict
    hallazgos: str | None = None
    firma_archivo_id: int | None = None
    responsable_persona_id: int
    lat: float | None = None
    lon: float | None = None


class TermografiaIn(Esquema):
    transformador_id: int | None = None
    punto_instalacion_id: int | None = None
    fecha: datetime
    temp_max_c: float | None = None
    temp_referencia_c: float | None = None
    delta_t_c: float = Field(ge=0, le=500)
    comparacion: str = Field(default="SIMILAR", pattern="^(SIMILAR|AMBIENTE)$")
    hallazgos: str | None = None
    lat: float | None = None
    lon: float | None = None
    informe_archivo_id: int | None = None
    responsable_persona_id: int | None = None
