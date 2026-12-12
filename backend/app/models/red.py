"""Copia local de la red del SIG (solo lectura desde el SIG)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, BigId, UTCDateTime

Coord = Numeric(10, 7)


class Zona(Base):
    __tablename__ = "zona"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(20), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    base_lat: Mapped[float | None] = mapped_column(Coord)  # base operativa (vehículos)
    base_lon: Mapped[float | None] = mapped_column(Coord)


class Subestacion(Base):
    __tablename__ = "subestacion"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo_sig: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    zona_id: Mapped[int] = mapped_column(ForeignKey("zona.id"), index=True)
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Alimentador(Base):
    __tablename__ = "alimentador"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo_sig: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    subestacion_id: Mapped[int] = mapped_column(ForeignKey("subestacion.id"), index=True)
    zona_id: Mapped[int] = mapped_column(ForeignKey("zona.id"), index=True)
    tension_kv: Mapped[float | None] = mapped_column(Numeric(6, 2))
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Poste(Base):
    __tablename__ = "poste"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo_sig: Mapped[str] = mapped_column(String(40), unique=True)
    codigo: Mapped[str] = mapped_column(String(40), index=True)  # código pintado en el poste
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"), index=True)
    lat: Mapped[float] = mapped_column(Coord)
    lon: Mapped[float] = mapped_column(Coord)
    direccion: Mapped[str | None] = mapped_column(String(300))
    sector: Mapped[str | None] = mapped_column(String(120), index=True)
    ciudad: Mapped[str | None] = mapped_column(String(80))
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (Index("ix_poste_latlon", "lat", "lon"),)


class EstructuraSig(Base):
    __tablename__ = "estructura_sig"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo_sig: Mapped[str] = mapped_column(String(40), unique=True)
    poste_id: Mapped[int] = mapped_column(ForeignKey("poste.id"), index=True)
    codigo_estructura: Mapped[str] = mapped_column(String(40))
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Cliente(Base):
    __tablename__ = "cliente"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo_unico: Mapped[str] = mapped_column(String(20), unique=True)
    nombre: Mapped[str] = mapped_column(String(200))
    cedula: Mapped[str | None] = mapped_column(String(20))  # dato personal
    telefono: Mapped[str | None] = mapped_column(String(20))  # dato personal
    categoria: Mapped[str] = mapped_column(String(20))  # RESIDENCIAL, COMERCIAL, INDUSTRIAL, ALUMBRADO
    direccion: Mapped[str | None] = mapped_column(String(300))
    sector: Mapped[str | None] = mapped_column(String(120), index=True)
    ciudad: Mapped[str | None] = mapped_column(String(80))
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    sensible: Mapped[bool] = mapped_column(Boolean, default=False)
    tipo_sensible: Mapped[str | None] = mapped_column(String(40))  # ELECTRODEPENDIENTE, SALUD, BOMBEO_AGUA
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)
    __table_args__ = (Index("ix_cliente_latlon", "lat", "lon"),)


class ClienteTransformador(Base):
    """Vínculo cliente → transformador según el SIG (por código SIG del transformador)."""

    __tablename__ = "cliente_transformador"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("cliente.id"), unique=True)
    transformador_codigo_sig: Mapped[str] = mapped_column(String(40), index=True)
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)


class SigTransformador(Base):
    """Copia cruda del registro de transformador en el SIG, con su huella."""

    __tablename__ = "sig_transformador"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo_sig: Mapped[str] = mapped_column(String(40), unique=True)
    serie: Mapped[str | None] = mapped_column(String(60), index=True)
    potencia_kva: Mapped[float | None] = mapped_column(Numeric(8, 2))
    fases: Mapped[int | None]
    poste_codigo_sig: Mapped[str | None] = mapped_column(String(40))
    alimentador_codigo_sig: Mapped[str | None] = mapped_column(String(40))
    estructura_codigo: Mapped[str | None] = mapped_column(String(40))
    lat: Mapped[float | None] = mapped_column(Coord)
    lon: Mapped[float | None] = mapped_column(Coord)
    estado_sig: Mapped[str | None] = mapped_column(String(30))
    num_clientes: Mapped[int] = mapped_column(default=0)
    fecha_edicion_sig: Mapped[datetime | None] = mapped_column(UTCDateTime)
    huella: Mapped[str] = mapped_column(String(64))
    huella_anterior: Mapped[str | None] = mapped_column(String(64))
    num_clientes_anterior: Mapped[int | None]
    vigente: Mapped[bool] = mapped_column(Boolean, default=True)  # False si desapareció del SIG
    datos: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    sig_ultima_lectura: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cambiado_en: Mapped[datetime | None] = mapped_column(UTCDateTime)
