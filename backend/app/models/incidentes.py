"""Centro de incidentes (módulo 6)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, BigId, UTCDateTime, ahora
from app.models.red import Coord


class MensajeCrudo(Base):
    """Mensaje original tal como llegó. Nunca se modifica."""

    __tablename__ = "mensaje_crudo"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    origen: Mapped[str] = mapped_column(String(20))  # FORMULARIO, WHATSAPP
    grupo: Mapped[str | None] = mapped_column(String(120))
    remitente: Mapped[str | None] = mapped_column(String(120))
    fecha_hora: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    texto: Mapped[str] = mapped_column(Text)
    adjuntos: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    huella: Mapped[str] = mapped_column(String(64), unique=True)  # evita duplicar la lectura
    recibido_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    # «Mis reportes» del guardia: filtra por usuario y ordena por id (sin este índice recorre toda la tabla)
    __table_args__ = (Index("ix_mensaje_crudo_usuario", "usuario_id", "id"),)


class MensajeProcesamiento(Base):
    __tablename__ = "mensaje_procesamiento"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    mensaje_id: Mapped[int] = mapped_column(ForeignKey("mensaje_crudo.id"), unique=True)
    metodo: Mapped[str] = mapped_column(String(20))  # PLANTILLA, CLASIFICADOR
    campos: Mapped[dict[str, Any]] = mapped_column(JSON)
    es_reporte: Mapped[bool] = mapped_column(Boolean, default=True)
    incidente_id: Mapped[int | None] = mapped_column(ForeignKey("incidente.id"))
    procesado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class Incidente(Base):
    __tablename__ = "incidente"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    tipo: Mapped[str] = mapped_column(String(40), index=True)
    prioridad: Mapped[int] = mapped_column(index=True)  # 1 crítica, 2 alta, 3 media, 4 baja
    prioridad_automatica: Mapped[int]
    motivos_prioridad: Mapped[list[str] | None] = mapped_column(JSON)
    estado: Mapped[str] = mapped_column(String(20), default="NUEVO", index=True)
    origen: Mapped[str] = mapped_column(String(20))
    reportado_por: Mapped[str | None] = mapped_column(String(120))
    reclamante_nombre: Mapped[str | None] = mapped_column(String(160))
    telefono: Mapped[str | None] = mapped_column(String(20))  # dato personal
    referencia: Mapped[str | None] = mapped_column(String(300))
    direccion: Mapped[str | None] = mapped_column(String(300))
    ciudad: Mapped[str | None] = mapped_column(String(80))
    codigo_unico: Mapped[str | None] = mapped_column(String(20))
    descripcion: Mapped[str] = mapped_column(Text)
    vulnerable: Mapped[bool] = mapped_column(Boolean, default=False)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("cliente.id"))
    transformador_id: Mapped[int | None] = mapped_column(ForeignKey("transformador.id"), index=True)
    punto_instalacion_id: Mapped[int | None] = mapped_column(ForeignKey("punto_instalacion.id"))
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"), index=True)
    subestacion_id: Mapped[int | None] = mapped_column(ForeignKey("subestacion.id"))
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    certeza_ubicacion: Mapped[str] = mapped_column(String(20), default="SIN_UBICAR")
    num_reportes: Mapped[int] = mapped_column(default=1)
    posible_falla_mayor: Mapped[bool] = mapped_column(Boolean, default=False)
    evento_adms_id: Mapped[int | None] = mapped_column(ForeignKey("evento_adms.id"))
    duplicado_de_id: Mapped[int | None] = mapped_column(ForeignKey("incidente.id"))
    cuadrilla_id: Mapped[int | None] = mapped_column(ForeignKey("cuadrilla.id"), index=True)
    motivo_cierre: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, index=True)
    validado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    asignado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    en_camino_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    en_sitio_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resuelto_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cerrado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ultimo_reporte_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    __table_args__ = (
        Index("ix_incidente_latlon", "lat", "lon"),
        # Agrupación de reportes repetidos y detección de falla mayor (app/services/incidentes.py): buscan entre
        # los abiertos con reporte reciente por cliente, por alimentador o por cercanía.
        Index("ix_incidente_cliente", "cliente_id", "ultimo_reporte_en"),
        Index("ix_incidente_estado_ultimo", "estado", "ultimo_reporte_en"),
        Index("ix_incidente_alimentador_estado", "alimentador_id", "estado", "ultimo_reporte_en"),
    )


class IncidenteReporte(Base):
    """Cada reporte (mensaje) que se agrupa en el incidente."""

    __tablename__ = "incidente_reporte"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    incidente_id: Mapped[int] = mapped_column(ForeignKey("incidente.id"), index=True)
    mensaje_id: Mapped[int] = mapped_column(ForeignKey("mensaje_crudo.id"))
    criterio_agrupacion: Mapped[str | None] = mapped_column(String(60))
    agregado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class Asignacion(Base):
    __tablename__ = "asignacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    incidente_id: Mapped[int] = mapped_column(ForeignKey("incidente.id"), index=True)
    cuadrilla_id: Mapped[int] = mapped_column(ForeignKey("cuadrilla.id"))
    asignado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    ot_id: Mapped[int | None] = mapped_column(ForeignKey("ot.id"))


class HistorialEstado(Base):
    __tablename__ = "historial_estado"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    incidente_id: Mapped[int] = mapped_column(ForeignKey("incidente.id"), index=True)
    estado_anterior: Mapped[str | None] = mapped_column(String(20))
    estado_nuevo: Mapped[str] = mapped_column(String(20))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    comentario: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class EstadoLectorWhatsapp(Base):
    __tablename__ = "estado_lector_whatsapp"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, index=True)
    estado: Mapped[str] = mapped_column(String(30))  # CONECTADO, REQUIERE_QR, DESCONECTADO, ERROR
    detalle: Mapped[str | None] = mapped_column(Text)
    mensajes_leidos: Mapped[int] = mapped_column(default=0)
