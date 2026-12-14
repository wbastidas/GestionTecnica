"""Horas extras técnicas (módulo 5) y copias de ADMS / Hunter."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, BigId, UTCDateTime, ahora
from app.models.red import Coord


class EventoAdms(Base):
    """Copia de incidentes/maniobras del ADMS/SCADA."""

    __tablename__ = "evento_adms"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    id_origen: Mapped[str] = mapped_column(String(60), unique=True)
    tipo: Mapped[str] = mapped_column(String(30))  # SALIDA, MANIOBRA, ALARMA
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"), index=True)
    inicio: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    descripcion: Mapped[str | None] = mapped_column(Text)
    operador_username: Mapped[str | None] = mapped_column(String(80), index=True)
    acciones: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    clientes_afectados: Mapped[int | None]
    leido_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class RecorridoGps(Base):
    """Copia del recorrido de Hunter (evidencia)."""

    __tablename__ = "recorrido_gps"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    placa: Mapped[str] = mapped_column(String(15))
    fecha_hora: Mapped[datetime] = mapped_column(UTCDateTime)
    lat: Mapped[float] = mapped_column(Coord)
    lon: Mapped[float] = mapped_column(Coord)
    velocidad_kmh: Mapped[float] = mapped_column(Numeric(6, 1))
    evento: Mapped[str | None] = mapped_column(String(30))  # ENCENDIDO, APAGADO, PARADA, MOVIMIENTO
    __table_args__ = (UniqueConstraint("placa", "fecha_hora", name="uq_gps_placa_hora"),
                      Index("ix_gps_placa_fecha", "placa", "fecha_hora"))


class SolicitudHE(Base):
    __tablename__ = "solicitud_he"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    persona_id: Mapped[int] = mapped_column(ForeignKey("persona.id"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    inicio: Mapped[datetime] = mapped_column(UTCDateTime)
    fin: Mapped[datetime] = mapped_column(UTCDateTime)
    horas_solicitadas: Mapped[float] = mapped_column(Numeric(5, 2))
    horas_respaldadas: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    porcentaje_respaldo: Mapped[float] = mapped_column(Numeric(5, 1), default=0)
    horas_recargo_50: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    horas_recargo_100: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    motivo: Mapped[str | None] = mapped_column(Text)
    resumen: Mapped[str | None] = mapped_column(Text)
    alertas: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    estado: Mapped[str] = mapped_column(String(25), default="GENERADA", index=True)
    requiere_director: Mapped[bool] = mapped_column(Boolean, default=False)
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    generada_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    generada_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    confirmada_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    exportada_en: Mapped[datetime | None] = mapped_column(UTCDateTime)

    evidencias: Mapped[list[EvidenciaHE]] = relationship(cascade="all, delete-orphan")


class EvidenciaHE(Base):
    __tablename__ = "evidencia_he"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    solicitud_id: Mapped[int] = mapped_column(ForeignKey("solicitud_he.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(25))  # OT, REPORTE, GPS, ADMS, INCIDENTE, TERMOGRAFIA, SEGURIDAD, ARCHIVO
    ref_id: Mapped[str | None] = mapped_column(String(60))
    inicio: Mapped[datetime | None] = mapped_column(UTCDateTime)
    fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    descripcion: Mapped[str] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    verificada: Mapped[bool] = mapped_column(Boolean, default=False)
    detalle: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class Feriado(Base):
    __tablename__ = "feriado"
    fecha: Mapped[date] = mapped_column(Date, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
