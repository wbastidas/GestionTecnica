"""Usuarios, roles, ámbitos, auditoría, parámetros y notificaciones."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, BigId, UTCDateTime, ahora


class Rol(Base):
    __tablename__ = "rol"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str | None] = mapped_column(String(400))


class Permiso(Base):
    """Catálogo de permisos (sembrado desde app.security.permisos)."""

    __tablename__ = "permiso"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(60), unique=True)
    descripcion: Mapped[str] = mapped_column(String(300))


class RolPermiso(Base):
    __tablename__ = "rol_permiso"
    rol_id: Mapped[int] = mapped_column(ForeignKey("rol.id"), primary_key=True)
    permiso_id: Mapped[int] = mapped_column(ForeignKey("permiso.id"), primary_key=True)


class Usuario(Base):
    __tablename__ = "usuario"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    nombre: Mapped[str] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(160))
    oidc_sub: Mapped[str | None] = mapped_column(String(80), unique=True)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    persona_id: Mapped[int | None] = mapped_column(ForeignKey("persona.id"))
    jefe_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    creado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    roles: Mapped[list[UsuarioRol]] = relationship(back_populates="usuario", cascade="all, delete-orphan")
    ambitos: Mapped[list[Ambito]] = relationship(back_populates="usuario", cascade="all, delete-orphan")


class UsuarioRol(Base):
    __tablename__ = "usuario_rol"
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), primary_key=True)
    rol_id: Mapped[int] = mapped_column(ForeignKey("rol.id"), primary_key=True)
    usuario: Mapped[Usuario] = relationship(back_populates="roles")
    rol: Mapped[Rol] = relationship()


class Ambito(Base):
    """Ámbito de acceso: UN (toda la unidad), ZONA, SUBESTACION o ALIMENTADOR."""

    __tablename__ = "ambito"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), index=True)
    nivel: Mapped[str] = mapped_column(String(20))
    ref_id: Mapped[int | None] = mapped_column(BigId)
    usuario: Mapped[Usuario] = relationship(back_populates="ambitos")
    __table_args__ = (UniqueConstraint("usuario_id", "nivel", "ref_id", name="uq_ambito_usuario_nivel_ref"),)


class Auditoria(Base):
    """Auditoría de solo agregar, encadenada por huella SHA-256."""

    __tablename__ = "auditoria"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, index=True)
    usuario_id: Mapped[int | None] = mapped_column(BigId, index=True)
    username: Mapped[str | None] = mapped_column(String(80))
    accion: Mapped[str] = mapped_column(String(60), index=True)
    entidad: Mapped[str | None] = mapped_column(String(60))
    entidad_id: Mapped[str | None] = mapped_column(String(60))
    detalle: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    huella_anterior: Mapped[str | None] = mapped_column(String(64))
    huella: Mapped[str] = mapped_column(String(64))
    __table_args__ = (Index("ix_auditoria_entidad", "entidad", "entidad_id"),)


class Parametro(Base):
    __tablename__ = "parametro"
    clave: Mapped[str] = mapped_column(String(80), primary_key=True)
    valor: Mapped[Any] = mapped_column(JSON)
    descripcion: Mapped[str] = mapped_column(String(400))
    modulo: Mapped[str] = mapped_column(String(30))
    actualizado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class CambioConfiguracion(Base):
    """Cambio de configuración con doble aprobación (solicitante + otro administrador)."""

    __tablename__ = "cambio_configuracion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    clave: Mapped[str] = mapped_column(String(80))
    valor_anterior: Mapped[Any] = mapped_column(JSON)
    valor_nuevo: Mapped[Any] = mapped_column(JSON)
    motivo: Mapped[str] = mapped_column(String(400))
    estado: Mapped[str] = mapped_column(String(20), default="PENDIENTE")
    solicitado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    solicitado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    resuelto_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    resuelto_en: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Notificacion(Base):
    __tablename__ = "notificacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), index=True)
    titulo: Mapped[str] = mapped_column(String(200))
    mensaje: Mapped[str] = mapped_column(Text)
    enlace: Mapped[str | None] = mapped_column(String(300))
    severidad: Mapped[str] = mapped_column(String(20), default="INFO")
    leida: Mapped[bool] = mapped_column(Boolean, default=False)
    creada_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)


class Aprobacion(Base):
    """Registro genérico de aprobaciones (reporte diario, HE, baja, movimientos)."""

    __tablename__ = "aprobacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    entidad: Mapped[str] = mapped_column(String(40))
    entidad_id: Mapped[int] = mapped_column(BigId)
    nivel: Mapped[str] = mapped_column(String(30))  # JEFE, DIRECTOR, BODEGA, TALLER...
    decision: Mapped[str] = mapped_column(String(20))  # APROBADO, RECHAZADO, DEVUELTO
    comentario: Mapped[str | None] = mapped_column(String(600))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    fecha: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    __table_args__ = (Index("ix_aprobacion_entidad", "entidad", "entidad_id"),)


class Secuencia(Base):
    """Correlativos (hojas de reporte, códigos de incidente)."""

    __tablename__ = "secuencia"
    clave: Mapped[str] = mapped_column(String(80), primary_key=True)
    valor: Mapped[int] = mapped_column(BigId, default=0)


class ConectorEjecucion(Base):
    """Cada conector registra cuándo leyó, cuántos registros trajo y si falló."""

    __tablename__ = "conector_ejecucion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    conector: Mapped[str] = mapped_column(String(40), index=True)
    operacion: Mapped[str] = mapped_column(String(80))
    inicio: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    fin: Mapped[datetime | None] = mapped_column(UTCDateTime)
    registros: Mapped[int] = mapped_column(default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
