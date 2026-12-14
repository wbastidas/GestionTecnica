"""Transformadores (equipo), puntos de instalación (ubicación técnica) y su historia."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, BigId, UTCDateTime, ahora
from app.models.red import Coord


class Transformador(Base):
    """Equipo físico, identificado por su número de serie de fábrica."""

    __tablename__ = "transformador"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    serie: Mapped[str] = mapped_column(String(60), unique=True)
    placa: Mapped[str | None] = mapped_column(String(60))
    fabricante: Mapped[str | None] = mapped_column(String(120))
    anio_fabricacion: Mapped[int | None]
    codigo_patrimonial: Mapped[str | None] = mapped_column(String(60), index=True)
    codigo_sig: Mapped[str | None] = mapped_column(String(40), index=True)
    # Eléctricos
    potencia_kva: Mapped[float] = mapped_column(Numeric(8, 2))
    fases: Mapped[int]
    tipo: Mapped[str] = mapped_column(String(20))  # CONVENCIONAL, AUTOPROTEGIDO, PADMOUNTED, POTENCIA
    tension_primaria_v: Mapped[float | None] = mapped_column(Numeric(9, 1))
    tension_secundaria_v: Mapped[str | None] = mapped_column(String(40))
    grupo_conexion: Mapped[str | None] = mapped_column(String(20))
    impedancia_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    taps: Mapped[str | None] = mapped_column(String(80))
    perdidas_vacio_w: Mapped[float | None] = mapped_column(Numeric(9, 1))
    perdidas_carga_w: Mapped[float | None] = mapped_column(Numeric(9, 1))
    # Aceite
    aceite_volumen_l: Mapped[float | None] = mapped_column(Numeric(8, 1))
    aceite_tipo: Mapped[str | None] = mapped_column(String(40))
    aceite_rigidez_kv: Mapped[float | None] = mapped_column(Numeric(5, 1))
    aceite_dga: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # ppm por gas (IEEE C57.104)
    aceite_fecha_analisis: Mapped[datetime | None] = mapped_column(UTCDateTime)
    pcb_certificado: Mapped[str | None] = mapped_column(String(80))
    pcb_ppm: Mapped[float | None] = mapped_column(Numeric(8, 2))
    tiene_medicion: Mapped[str | None] = mapped_column(String(20))  # REGISTRADOR, TOTALIZADOR, AMI
    # Estado derivado del último evento válido (caché, se recalcula)
    estado: Mapped[str] = mapped_column(String(20), index=True)
    punto_instalacion_id: Mapped[int | None] = mapped_column(ForeignKey("punto_instalacion.id"), index=True)
    bodega: Mapped[str | None] = mapped_column(String(60))
    creado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    punto: Mapped[PuntoInstalacion | None] = relationship(foreign_keys=[punto_instalacion_id])


class PuntoInstalacion(Base):
    """Ubicación técnica: la posición del SIG en un poste y estructura."""

    __tablename__ = "punto_instalacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(60), unique=True)
    codigo_sig: Mapped[str | None] = mapped_column(String(40), index=True)
    poste_id: Mapped[int] = mapped_column(ForeignKey("poste.id"), index=True)
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"), index=True)
    subestacion_id: Mapped[int | None] = mapped_column(ForeignKey("subestacion.id"))
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    estructura_codigo: Mapped[str | None] = mapped_column(String(40))
    lat: Mapped[float] = mapped_column(Coord)
    lon: Mapped[float] = mapped_column(Coord)
    es_banco: Mapped[bool] = mapped_column(Boolean, default=False)
    max_transformadores: Mapped[int] = mapped_column(default=1)
    creado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    __table_args__ = (Index("ix_punto_latlon", "lat", "lon"),)


class EventoTransformador(Base):
    """Evento de solo agregar. Una corrección es otro evento que anula a este."""

    __tablename__ = "evento_transformador"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    client_uuid: Mapped[str | None] = mapped_column(String(36), unique=True)  # idempotencia sin conexión
    transformador_id: Mapped[int] = mapped_column(ForeignKey("transformador.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(30))
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    registrado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    estado_anterior: Mapped[str | None] = mapped_column(String(20))
    estado_nuevo: Mapped[str | None] = mapped_column(String(20))
    ot_id: Mapped[int | None] = mapped_column(ForeignKey("ot.id"), index=True)
    cuadrilla_id: Mapped[int | None] = mapped_column(ForeignKey("cuadrilla.id"))
    responsables: Mapped[list[str] | None] = mapped_column(JSON)
    punto_instalacion_id: Mapped[int | None] = mapped_column(ForeignKey("punto_instalacion.id"), index=True)
    poste_id: Mapped[int | None] = mapped_column(ForeignKey("poste.id"))
    estructura_codigo: Mapped[str | None] = mapped_column(String(40))
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"))
    subestacion_id: Mapped[int | None] = mapped_column(ForeignKey("subestacion.id"))
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    gps_precision_m: Mapped[float | None] = mapped_column(Numeric(8, 1))
    protecciones: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    mediciones: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    materiales: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    datos: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # datos específicos del tipo
    observacion: Mapped[str | None] = mapped_column(Text)
    anula_evento_id: Mapped[int | None] = mapped_column(ForeignKey("evento_transformador.id"))
    motivo_anulacion: Mapped[str | None] = mapped_column(String(400))
    registrado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))


class EventoFoto(Base):
    __tablename__ = "evento_foto"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    evento_id: Mapped[int] = mapped_column(ForeignKey("evento_transformador.id"), index=True)
    archivo_id: Mapped[int] = mapped_column(ForeignKey("archivo.id"))
    tipo_foto: Mapped[str] = mapped_column(String(30))  # PLACA, ESTRUCTURA_ANTES, ESTRUCTURA_DESPUES, PUESTA_TIERRA, OTRA


class PruebaTaller(Base):
    __tablename__ = "prueba_taller"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    transformador_id: Mapped[int] = mapped_column(ForeignKey("transformador.id"), index=True)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime)
    pruebas: Mapped[dict[str, Any]] = mapped_column(JSON)  # relación de transformación, aislamiento, rigidez, etc.
    diagnostico: Mapped[str] = mapped_column(Text)
    resultado: Mapped[str] = mapped_column(String(20))  # APROBADO, REPARABLE, PROPUESTA_BAJA
    reparacion: Mapped[str | None] = mapped_column(Text)
    informe_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    registrado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    registrado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class SolicitudBaja(Base):
    """La baja exige informe de taller, aprobación de jefatura y dirección y disposición del aceite."""

    __tablename__ = "solicitud_baja"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    transformador_id: Mapped[int] = mapped_column(ForeignKey("transformador.id"), index=True)
    motivo: Mapped[str] = mapped_column(String(30))  # TALLER, HURTO, SINIESTRO
    prueba_taller_id: Mapped[int | None] = mapped_column(ForeignKey("prueba_taller.id"))
    informe_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    disposicion_aceite: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    estado: Mapped[str] = mapped_column(String(30), default="PENDIENTE_JEFE")
    solicitado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    solicitado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    evento_id: Mapped[int | None] = mapped_column(ForeignKey("evento_transformador.id"))


class Termografia(Base):
    __tablename__ = "termografia"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    transformador_id: Mapped[int | None] = mapped_column(ForeignKey("transformador.id"), index=True)
    punto_instalacion_id: Mapped[int | None] = mapped_column(ForeignKey("punto_instalacion.id"))
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    temp_max_c: Mapped[float | None] = mapped_column(Numeric(5, 1))
    temp_referencia_c: Mapped[float | None] = mapped_column(Numeric(5, 1))
    delta_t_c: Mapped[float] = mapped_column(Numeric(5, 1))
    comparacion: Mapped[str] = mapped_column(String(20), default="SIMILAR")  # SIMILAR o AMBIENTE
    clasificacion_neta: Mapped[int]  # 1 posible deficiencia … 4 deficiencia mayor
    hallazgos: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    informe_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    responsable_persona_id: Mapped[int | None] = mapped_column(ForeignKey("persona.id"))
    registrado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))


class Archivo(Base):
    """Referencia a un objeto en MinIO. El archivo nunca se borra; solo se anula."""

    __tablename__ = "archivo"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    bucket: Mapped[str] = mapped_column(String(60))
    clave: Mapped[str] = mapped_column(String(80), unique=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    tipo_mime: Mapped[str] = mapped_column(String(80))
    tamano: Mapped[int] = mapped_column(BigId)
    nombre_original: Mapped[str | None] = mapped_column(String(200))
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    gps_precision_m: Mapped[float | None] = mapped_column(Numeric(8, 1))
    fecha_captura: Mapped[datetime | None] = mapped_column(UTCDateTime)
    subido_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    anulado: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo_anulacion: Mapped[str | None] = mapped_column(String(400))
    anulado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
