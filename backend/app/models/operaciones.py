"""Personal, cuadrillas, OT (copia) y reporte diario de Operaciones."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, BigId, UTCDateTime, ahora
from app.models.red import Coord


class Persona(Base):
    __tablename__ = "persona"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    cedula: Mapped[str] = mapped_column(String(20), unique=True)  # dato personal
    nombres: Mapped[str] = mapped_column(String(160))
    cargo: Mapped[str] = mapped_column(String(120))
    area: Mapped[str] = mapped_column(String(30))  # DISTRIBUCION, COMERCIAL, CONTROL, SEGURIDAD, TERMOGRAFIA, BODEGA, TALLER
    regimen_laboral: Mapped[str] = mapped_column(String(30), default="CODIGO_TRABAJO")  # CODIGO_TRABAJO, LOSEP
    telefono: Mapped[str | None] = mapped_column(String(20))  # dato personal
    cuadrilla_id: Mapped[int | None] = mapped_column(ForeignKey("cuadrilla.id"), index=True)
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)


class Cuadrilla(Base):
    __tablename__ = "cuadrilla"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    tipo: Mapped[str] = mapped_column(String(30), default="DISTRIBUCION")
    zona_id: Mapped[int] = mapped_column(ForeignKey("zona.id"), index=True)
    vehiculo_placa: Mapped[str | None] = mapped_column(String(15))
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class AsignacionMaterial(Base):
    """Material entregado por bodega a una cuadrilla (para validar el reporte diario)."""

    __tablename__ = "asignacion_material"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    cuadrilla_id: Mapped[int] = mapped_column(ForeignKey("cuadrilla.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("catalogo_material.id"))
    cantidad: Mapped[float] = mapped_column(Numeric(10, 2))
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    entregado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))


class OT(Base):
    """Copia de cada OT leída del sistema propio de CNEL (conserva el id de origen)."""

    __tablename__ = "ot"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    sistema_origen: Mapped[str] = mapped_column(String(30), default="OT_CNEL")
    id_origen: Mapped[str] = mapped_column(String(60))
    tipo: Mapped[str] = mapped_column(String(40))  # EMERGENCIA, MANTENIMIENTO, MANIOBRA, CORTE, RECONEXION, INSPECCION, CAMBIO_MEDIDOR, INSTALACION_TRAFO...
    area: Mapped[str] = mapped_column(String(30), default="DISTRIBUCION")
    descripcion: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[str] = mapped_column(String(30))
    cuadrilla_id: Mapped[int | None] = mapped_column(ForeignKey("cuadrilla.id"), index=True)
    fecha_asignacion: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    fecha_inicio: Mapped[datetime | None] = mapped_column(UTCDateTime)
    fecha_fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    poste_codigo: Mapped[str | None] = mapped_column(String(40))
    cliente_codigo: Mapped[str | None] = mapped_column(String(20))
    direccion: Mapped[str | None] = mapped_column(String(300))
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"))
    datos_origen: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    leida_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    __table_args__ = (UniqueConstraint("sistema_origen", "id_origen", name="uq_ot_origen"),)


class ReporteDiario(Base):
    __tablename__ = "reporte_diario"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    client_uuid: Mapped[str | None] = mapped_column(String(36), unique=True)
    hoja_numero: Mapped[str | None] = mapped_column(String(40), unique=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    unidad: Mapped[str] = mapped_column(String(60))
    zona_id: Mapped[int] = mapped_column(ForeignKey("zona.id"), index=True)
    cuadrilla_id: Mapped[int] = mapped_column(ForeignKey("cuadrilla.id"), index=True)
    jefe_guardia_id: Mapped[int] = mapped_column(ForeignKey("persona.id"))
    liniero1_id: Mapped[int | None] = mapped_column(ForeignKey("persona.id"))  # conductor
    liniero2_id: Mapped[int | None] = mapped_column(ForeignKey("persona.id"))  # no conductor
    hora_inicio: Mapped[datetime | None] = mapped_column(UTCDateTime)
    hora_fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    estado: Mapped[str] = mapped_column(String(20), default="BORRADOR", index=True)
    observacion_revision: Mapped[str | None] = mapped_column(Text)
    firma_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    creado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    creado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    enviado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revisado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    aprobado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    aprobado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)

    actividades: Mapped[list[ReporteActividad]] = relationship(
        back_populates="reporte", cascade="all, delete-orphan", order_by="ReporteActividad.hora_inicio"
    )
    confirmaciones: Mapped[list[ReporteConfirmacion]] = relationship(cascade="all, delete-orphan")


class ReporteConfirmacion(Base):
    """Confirmación de cada integrante de la cuadrilla del día."""

    __tablename__ = "reporte_confirmacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    reporte_id: Mapped[int] = mapped_column(ForeignKey("reporte_diario.id"), index=True)
    persona_id: Mapped[int] = mapped_column(ForeignKey("persona.id"))
    rol_en_cuadrilla: Mapped[str] = mapped_column(String(30))
    confirmado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    confirmado_por_usuario: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    __table_args__ = (UniqueConstraint("reporte_id", "persona_id", name="uq_conf_reporte_persona"),)


class ReporteActividad(Base):
    __tablename__ = "reporte_actividad"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    reporte_id: Mapped[int] = mapped_column(ForeignKey("reporte_diario.id"), index=True)
    ot_id: Mapped[int | None] = mapped_column(ForeignKey("ot.id"))
    actividad_id: Mapped[int] = mapped_column(ForeignKey("catalogo_actividad.id"))
    detalle: Mapped[str | None] = mapped_column(Text)
    hora_inicio: Mapped[datetime] = mapped_column(UTCDateTime)
    hora_fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    direccion: Mapped[str | None] = mapped_column(String(300))
    tramite: Mapped[str | None] = mapped_column(String(60))
    incidente_id: Mapped[int | None] = mapped_column(ForeignKey("incidente.id"))
    poste_id: Mapped[int | None] = mapped_column(ForeignKey("poste.id"))
    poste_codigo: Mapped[str | None] = mapped_column(String(40))
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    gps_precision_m: Mapped[float | None] = mapped_column(Numeric(8, 1))
    transformador_instalado_serie: Mapped[str | None] = mapped_column(String(60))
    transformador_retirado_serie: Mapped[str | None] = mapped_column(String(60))
    estructura_codigo: Mapped[str | None] = mapped_column(String(40))
    datos_evento: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # protecciones, mediciones
    eventos_generados: Mapped[list[int] | None] = mapped_column(JSON)
    fotos: Mapped[list[int] | None] = mapped_column(JSON)  # ids de archivo

    reporte: Mapped[ReporteDiario] = relationship(back_populates="actividades")
    materiales: Mapped[list[ReporteMaterial]] = relationship(cascade="all, delete-orphan")


class ReporteMaterial(Base):
    __tablename__ = "reporte_material"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    actividad_id: Mapped[int] = mapped_column(ForeignKey("reporte_actividad.id"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("catalogo_material.id"))
    tipo: Mapped[str] = mapped_column(String(15))  # RETIRADO, REUTILIZADO, NUEVO
    cantidad: Mapped[float] = mapped_column(Numeric(10, 2))
    transformador_serie: Mapped[str | None] = mapped_column(String(60))
    __table_args__ = (Index("ix_repmat_material", "material_id"),)


class InspeccionSeguridad(Base):
    __tablename__ = "inspeccion_seguridad"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(30))  # INSPECCION, ACOMPANAMIENTO, INVESTIGACION
    fecha_inicio: Mapped[datetime] = mapped_column(UTCDateTime)
    fecha_fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ot_id: Mapped[int | None] = mapped_column(ForeignKey("ot.id"))
    incidente_id: Mapped[int | None] = mapped_column(ForeignKey("incidente.id"))
    lista_verificacion: Mapped[dict[str, Any]] = mapped_column(JSON)
    hallazgos: Mapped[str | None] = mapped_column(Text)
    firma_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    responsable_persona_id: Mapped[int] = mapped_column(ForeignKey("persona.id"))
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    estado: Mapped[str] = mapped_column(String(20), default="REGISTRADA")
    registrado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
