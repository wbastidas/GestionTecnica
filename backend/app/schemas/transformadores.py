from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.schemas.comun import Esquema, FotoRef, Salida


class FichaTecnica(Esquema):
    serie: str = Field(min_length=3, max_length=60)
    placa: str | None = Field(default=None, max_length=60)
    fabricante: str | None = Field(default=None, max_length=120)
    anio_fabricacion: int | None = Field(default=None, ge=1950, le=2100)
    codigo_patrimonial: str | None = Field(default=None, max_length=60)
    potencia_kva: float = Field(gt=0, le=100000)
    fases: int = Field(ge=1, le=3)
    tipo: str = Field(pattern="^(CONVENCIONAL|AUTOPROTEGIDO|PADMOUNTED|POTENCIA)$")
    tension_primaria_v: float | None = Field(default=None, gt=0)
    tension_secundaria_v: str | None = Field(default=None, max_length=40)
    grupo_conexion: str | None = Field(default=None, max_length=20)
    impedancia_pct: float | None = Field(default=None, gt=0, lt=30)
    taps: str | None = Field(default=None, max_length=80)
    perdidas_vacio_w: float | None = Field(default=None, ge=0)
    perdidas_carga_w: float | None = Field(default=None, ge=0)
    aceite_volumen_l: float | None = Field(default=None, ge=0)
    aceite_tipo: str | None = Field(default=None, max_length=40)
    aceite_rigidez_kv: float | None = Field(default=None, ge=0, le=100)
    aceite_dga: dict[str, float] | None = None
    pcb_certificado: str | None = Field(default=None, max_length=80)
    pcb_ppm: float | None = Field(default=None, ge=0)
    tiene_medicion: str | None = Field(default=None, pattern="^(REGISTRADOR|TOTALIZADOR|AMI)$")


class FichaParcial(Esquema):
    placa: str | None = None
    fabricante: str | None = None
    anio_fabricacion: int | None = Field(default=None, ge=1950, le=2100)
    codigo_patrimonial: str | None = None
    tension_primaria_v: float | None = None
    tension_secundaria_v: str | None = None
    grupo_conexion: str | None = None
    impedancia_pct: float | None = None
    taps: str | None = None
    perdidas_vacio_w: float | None = None
    perdidas_carga_w: float | None = None
    aceite_volumen_l: float | None = None
    aceite_tipo: str | None = None
    aceite_rigidez_kv: float | None = None
    aceite_dga: dict[str, float] | None = None
    pcb_certificado: str | None = None
    pcb_ppm: float | None = None
    tiene_medicion: str | None = Field(default=None, pattern="^(REGISTRADOR|TOTALIZADOR|AMI)$")
    motivo: str = Field(min_length=5, max_length=400)


class Protecciones(Esquema):
    fusible_tipo: str | None = Field(default=None, max_length=20)
    fusible_amperaje: float | None = Field(default=None, ge=0, le=400)
    pararrayos: bool | None = None
    pararrayos_kv: float | None = Field(default=None, ge=0, le=100)


class Mediciones(Esquema):
    tension_v: dict[str, float] | None = None  # {"A": 121.3, "B": ...}
    corriente_a: dict[str, float] | None = None
    resistencia_tierra_ohm: float | None = Field(default=None, ge=0, le=10000)


class MaterialUsado(Esquema):
    material_codigo: str
    cantidad: float = Field(gt=0)


class EventoIn(Esquema):
    client_uuid: str | None = Field(default=None, min_length=36, max_length=36)
    tipo: str = Field(pattern="^(RECEPCION_CONFORME|RESERVA|LIBERACION_RESERVA|INSTALACION|RETIRO|INGRESO_TALLER|"
                              "HURTO|SINIESTRO|MEDICION|INSPECCION)$")
    fecha: datetime | None = None
    ot_id: int | None = None
    cuadrilla_id: int | None = None
    responsables: list[str] | None = None
    poste_id: int | None = None
    poste_codigo: str | None = None
    punto_instalacion_id: int | None = None
    declarar_banco: bool = False
    estructura_codigo: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    gps_precision_m: float | None = Field(default=None, ge=0)
    protecciones: Protecciones | None = None
    mediciones: Mediciones | None = None
    materiales: list[MaterialUsado] | None = None
    fotos: list[FotoRef] = []
    observacion: str | None = Field(default=None, max_length=4000)
    datos: dict[str, Any] | None = None


class IngresoBodegaIn(Esquema):
    client_uuid: str | None = Field(default=None, min_length=36, max_length=36)
    ficha: FichaTecnica
    bodega: str = Field(max_length=60)
    origen: str = Field(pattern="^(COMPRA|DEVOLUCION|TRASPASO|RECUPERADO)$")
    documento: str | None = Field(default=None, max_length=80)  # orden de compra, acta
    fotos: list[FotoRef] = []
    observacion: str | None = None


class AnulacionIn(Esquema):
    evento_id: int
    motivo: str = Field(min_length=10, max_length=400)


class PruebaTallerIn(Esquema):
    pruebas: dict[str, Any]
    diagnostico: str = Field(min_length=5)
    resultado: str = Field(pattern="^(APROBADO|REPARABLE|PROPUESTA_BAJA)$")
    reparacion: str | None = None
    informe_archivo_id: int | None = None
    aceite_rigidez_kv: float | None = None
    aceite_dga: dict[str, float] | None = None


class SolicitudBajaIn(Esquema):
    motivo: str = Field(pattern="^(TALLER|HURTO|SINIESTRO)$")
    prueba_taller_id: int | None = None
    informe_archivo_id: int
    disposicion_aceite: dict[str, Any]


class TransformadorOut(Salida):
    id: int
    serie: str
    placa: str | None
    fabricante: str | None
    anio_fabricacion: int | None
    codigo_patrimonial: str | None
    codigo_sig: str | None
    potencia_kva: float
    fases: int
    tipo: str
    estado: str
    bodega: str | None
    punto_instalacion_id: int | None
    tension_primaria_v: float | None = None
    tension_secundaria_v: str | None = None
    grupo_conexion: str | None = None
    impedancia_pct: float | None = None
    taps: str | None = None
    perdidas_vacio_w: float | None = None
    perdidas_carga_w: float | None = None
    aceite_volumen_l: float | None = None
    aceite_tipo: str | None = None
    aceite_rigidez_kv: float | None = None
    aceite_dga: dict | None = None
    pcb_certificado: str | None = None
    pcb_ppm: float | None = None
    tiene_medicion: str | None = None
