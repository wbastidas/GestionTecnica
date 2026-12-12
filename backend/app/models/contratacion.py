"""Control de procesos de contratación pública: fases preparatoria y precontractual hasta la adjudicación."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, BigId, UTCDateTime, ahora


class ProcesoContratacion(Base):
    __tablename__ = "proceso_contratacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)  # correlativo interno CP-AAAA-NNNN
    codigo_portal: Mapped[str | None] = mapped_column(String(60), index=True)  # código del Portal de Compras Públicas
    objeto: Mapped[str] = mapped_column(String(500))
    tipo_objeto: Mapped[str] = mapped_column(String(20))  # BIEN, SERVICIO, OBRA, CONSULTORIA
    procedimiento: Mapped[str] = mapped_column(String(30), index=True)
    categoria_especial: Mapped[int | None] = mapped_column(Integer)  # LOSNCP 38, numerales 1-9
    cpc: Mapped[str | None] = mapped_column(String(20), index=True)
    presupuesto_referencial: Mapped[float | None] = mapped_column(Numeric(14, 2))  # sin impuestos (RG 75)
    anio: Mapped[int] = mapped_column(Integer, index=True)
    unidad_requirente: Mapped[str] = mapped_column(String(160))
    responsable_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), index=True)
    # EN_PREPARACION, EN_CURSO (precontractual), ADJUDICADO, DESIERTO, CANCELADO
    estado: Mapped[str] = mapped_column(String(20), default="EN_PREPARACION", index=True)
    fase: Mapped[str] = mapped_column(String(20), default="PREPARATORIA")
    etapa_actual: Mapped[str | None] = mapped_column(String(40))
    reclamo_activo: Mapped[bool] = mapped_column(Boolean, default=False)  # reclamo o supervisión del SERCOP
    reclamo_detalle: Mapped[str | None] = mapped_column(Text)
    adjudicatario_nombre: Mapped[str | None] = mapped_column(String(200))
    adjudicatario_ruc: Mapped[str | None] = mapped_column(String(13))
    monto_adjudicado: Mapped[float | None] = mapped_column(Numeric(14, 2))
    fecha_cierre: Mapped[date | None] = mapped_column(Date)
    motivo_cierre: Mapped[str | None] = mapped_column(Text)
    resolucion_cierre_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    client_uuid: Mapped[str | None] = mapped_column(String(36), unique=True)
    creado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    creado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    actualizado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, onupdate=ahora)


class ProcesoEtapa(Base):
    __tablename__ = "proceso_etapa"
    __table_args__ = (UniqueConstraint("proceso_id", "codigo"),)
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    proceso_id: Mapped[int] = mapped_column(ForeignKey("proceso_contratacion.id"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    codigo: Mapped[str] = mapped_column(String(40))
    nombre: Mapped[str] = mapped_column(String(160))
    fase: Mapped[str] = mapped_column(String(20))
    base_legal: Mapped[str | None] = mapped_column(String(120))
    estado: Mapped[str] = mapped_column(String(20), default="PENDIENTE")  # PENDIENTE, EN_CURSO, COMPLETADA
    fecha_limite: Mapped[date | None] = mapped_column(Date)  # del cronograma del proceso
    fecha_inicio: Mapped[datetime | None] = mapped_column(UTCDateTime)
    fecha_fin: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProcesoDocumento(Base):
    __tablename__ = "proceso_documento"
    __table_args__ = (UniqueConstraint("proceso_id", "codigo"),)
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    proceso_id: Mapped[int] = mapped_column(ForeignKey("proceso_contratacion.id"), index=True)
    etapa_codigo: Mapped[str] = mapped_column(String(40))
    orden: Mapped[int] = mapped_column(Integer)
    codigo: Mapped[str] = mapped_column(String(40))
    nombre: Mapped[str] = mapped_column(String(200))
    base_legal: Mapped[str | None] = mapped_column(String(120))
    obligatorio: Mapped[bool] = mapped_column(Boolean, default=True)
    # PENDIENTE, CARGADO (por revisar), APROBADO, OBSERVADO, NO_APLICA
    estado: Mapped[str] = mapped_column(String(20), default="PENDIENTE")
    archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    referencia: Mapped[str | None] = mapped_column(String(120))  # número de memorando, resolución, certificación
    fecha_documento: Mapped[date | None] = mapped_column(Date)
    observacion: Mapped[str | None] = mapped_column(Text)
    cargado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    cargado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revisado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    revisado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    comentario_revision: Mapped[str | None] = mapped_column(Text)
