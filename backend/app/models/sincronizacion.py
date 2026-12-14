"""Sincronización con el SIG: ejecuciones, diferencias, alarmas y solicitudes al Área SIG."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, BigId, UTCDateTime, ahora


class SyncEjecucion(Base):
    __tablename__ = "sync_ejecucion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))  # INICIAL, PROGRAMADA, DEMANDA
    inicio: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    estado: Mapped[str] = mapped_column(String(20), default="EN_CURSO")  # EN_CURSO, OK, ERROR
    leidos: Mapped[int] = mapped_column(default=0)
    nuevos: Mapped[int] = mapped_column(default=0)
    cambiados: Mapped[int] = mapped_column(default=0)
    desaparecidos: Mapped[int] = mapped_column(default=0)
    alarmas_creadas: Mapped[int] = mapped_column(default=0)
    resumen: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)


class SyncDiferencia(Base):
    __tablename__ = "sync_diferencia"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    ejecucion_id: Mapped[int] = mapped_column(ForeignKey("sync_ejecucion.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(40))
    codigo_sig: Mapped[str | None] = mapped_column(String(40))
    transformador_id: Mapped[int | None] = mapped_column(ForeignKey("transformador.id"))
    detalle: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    alarma_id: Mapped[int | None] = mapped_column(ForeignKey("alarma_sig.id"))


class AlarmaSig(Base):
    __tablename__ = "alarma_sig"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(40), index=True)
    severidad: Mapped[str] = mapped_column(String(10))  # ALTA, MEDIA, BAJA
    lado: Mapped[str] = mapped_column(String(10))  # SISTEMA, SIG, AMBOS
    estado: Mapped[str] = mapped_column(String(25), default="ABIERTA", index=True)
    clave: Mapped[str] = mapped_column(String(120), index=True)  # evita duplicar alarmas abiertas
    descripcion: Mapped[str] = mapped_column(Text)
    detalle: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    transformador_id: Mapped[int | None] = mapped_column(ForeignKey("transformador.id"), index=True)
    codigo_sig: Mapped[str | None] = mapped_column(String(40))
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"))
    responsable_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    plazo: Mapped[datetime] = mapped_column(UTCDateTime)
    nivel_escalamiento: Mapped[int] = mapped_column(default=0)  # 0 responsable, 1 jefe, 2 director
    creada_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    ejecucion_id: Mapped[int | None] = mapped_column(ForeignKey("sync_ejecucion.id"))
    cerrada_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cerrada_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    resolucion: Mapped[str | None] = mapped_column(String(30))
    evidencia_cierre: Mapped[str | None] = mapped_column(Text)
    evidencia_archivo_id: Mapped[int | None] = mapped_column(ForeignKey("archivo.id"))
    __table_args__ = (Index("ix_alarma_clave_estado", "clave", "estado"),)


class AlarmaHistorial(Base):
    __tablename__ = "alarma_historial"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    alarma_id: Mapped[int] = mapped_column(ForeignKey("alarma_sig.id"), index=True)
    estado_anterior: Mapped[str | None] = mapped_column(String(25))
    estado_nuevo: Mapped[str] = mapped_column(String(25))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    comentario: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class SolicitudSig(Base):
    """Bandeja de solicitudes de corrección para el Área SIG (el sistema nunca escribe en el SIG)."""

    __tablename__ = "solicitud_sig"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    alarma_id: Mapped[int | None] = mapped_column(ForeignKey("alarma_sig.id"), index=True)
    codigo_sig: Mapped[str | None] = mapped_column(String(40))
    transformador_id: Mapped[int | None] = mapped_column(ForeignKey("transformador.id"))
    accion: Mapped[str] = mapped_column(String(40))  # CREAR, ACTUALIZAR, DAR_DE_BAJA, REUBICAR
    descripcion: Mapped[str] = mapped_column(Text)
    datos_propuestos: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    estado: Mapped[str] = mapped_column(String(20), default="PENDIENTE")  # PENDIENTE, ATENDIDA, RECHAZADA
    creada_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    atendida_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    atendida_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    comentario: Mapped[str | None] = mapped_column(Text)
