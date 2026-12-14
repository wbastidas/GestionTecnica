"""Catálogos cargados por el administrador, con vigencia."""
from __future__ import annotations

from datetime import date

from sqlalchemy import JSON, Boolean, Date, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, BigId


class CatalogoEstructura(Base):
    """Catálogo homologado de estructuras de CNEL EP (tabla maestra)."""

    __tablename__ = "catalogo_estructura"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    descripcion: Mapped[str] = mapped_column(String(300))
    fases: Mapped[int]  # 1, 2 o 3
    potencia_min_kva: Mapped[float] = mapped_column(Numeric(8, 2))
    potencia_max_kva: Mapped[float] = mapped_column(Numeric(8, 2))
    tipos_transformador: Mapped[list[str]] = mapped_column(JSON)  # CONVENCIONAL, AUTOPROTEGIDO, PADMOUNTED, POTENCIA
    permite_banco: Mapped[bool] = mapped_column(Boolean, default=False)
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)


class CatalogoMaterial(Base):
    __tablename__ = "catalogo_material"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    descripcion: Mapped[str] = mapped_column(String(300))
    unidad: Mapped[str] = mapped_column(String(20))
    es_transformador: Mapped[bool] = mapped_column(Boolean, default=False)
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)


class CatalogoActividad(Base):
    __tablename__ = "catalogo_actividad"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    descripcion: Mapped[str] = mapped_column(String(300))
    area: Mapped[str] = mapped_column(String(30))  # DISTRIBUCION, COMERCIAL, CONTROL, SEGURIDAD, TERMOGRAFIA
    evento_transformador: Mapped[str | None] = mapped_column(String(20))  # INSTALACION, RETIRO, CAMBIO
    es_emergencia: Mapped[bool] = mapped_column(Boolean, default=False)
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)


class TipoIncidente(Base):
    __tablename__ = "tipo_incidente"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    prioridad_base: Mapped[int]  # 1 crítica … 4 baja
    palabras_clave: Mapped[list[str]] = mapped_column(JSON)
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)


class CatalogoPerdidas(Base):
    """Pérdidas máximas admisibles de transformadores de distribución (NTE INEN 2114 monofásicos, 2115 trifásicos).

    Se compara con las pérdidas del protocolo de fábrica de cada equipo. Los valores se cargan o corrigen con el
    importador de Excel a partir de la edición vigente de cada norma."""

    __tablename__ = "catalogo_perdidas"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)  # p. ej. INEN2114-25
    norma: Mapped[str] = mapped_column(String(40))  # NTE INEN 2114 / NTE INEN 2115
    fases: Mapped[int]
    potencia_kva: Mapped[float] = mapped_column(Numeric(8, 2))
    perdidas_vacio_max_w: Mapped[float] = mapped_column(Numeric(10, 1))
    perdidas_carga_max_w: Mapped[float] = mapped_column(Numeric(10, 1))
    fuente: Mapped[str | None] = mapped_column(String(200))
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)
