"""Cargabilidad (módulo 2) y riesgo (módulo 3)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, BigId, UTCDateTime, ahora


class ConsumoClienteMensual(Base):
    __tablename__ = "consumo_cliente_mensual"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("cliente.id"))
    periodo: Mapped[str] = mapped_column(String(7))  # AAAA-MM
    energia_kwh: Mapped[float] = mapped_column(Numeric(12, 2))
    __table_args__ = (UniqueConstraint("cliente_id", "periodo", name="uq_consumo_cliente_periodo"),
                      Index("ix_consumo_periodo", "periodo"))


class MedicionCabeceraHoraria(Base):
    __tablename__ = "medicion_cabecera_horaria"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    alimentador_id: Mapped[int] = mapped_column(ForeignKey("alimentador.id"))
    fecha_hora: Mapped[datetime] = mapped_column(UTCDateTime)
    p_kw: Mapped[float] = mapped_column(Numeric(12, 2))
    q_kvar: Mapped[float] = mapped_column(Numeric(12, 2))
    __table_args__ = (UniqueConstraint("alimentador_id", "fecha_hora", name="uq_cabecera_alim_hora"),)


class MedicionTransformadorHoraria(Base):
    """Medición real (registrador, totalizador o AMI)."""

    __tablename__ = "medicion_transformador_horaria"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    transformador_id: Mapped[int] = mapped_column(ForeignKey("transformador.id"))
    fecha_hora: Mapped[datetime] = mapped_column(UTCDateTime)
    p_kw: Mapped[float] = mapped_column(Numeric(10, 2))
    q_kvar: Mapped[float] = mapped_column(Numeric(10, 2))
    __table_args__ = (UniqueConstraint("transformador_id", "fecha_hora", name="uq_medtrafo_hora"),)


class CurvaTipo(Base):
    """Curva de carga típica por categoría, temporada (SECA/LLUVIOSA), tipo de día y hora."""

    __tablename__ = "curva_tipo"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    categoria: Mapped[str] = mapped_column(String(20))
    temporada: Mapped[str] = mapped_column(String(10))
    tipo_dia: Mapped[str] = mapped_column(String(10), default="LABORABLE")  # LABORABLE, FIN_SEMANA
    hora: Mapped[int]
    valor: Mapped[float] = mapped_column(Numeric(8, 4))
    fuente: Mapped[str] = mapped_column(String(80), default="mediciones UN")
    __table_args__ = (UniqueConstraint("categoria", "temporada", "tipo_dia", "hora", name="uq_curva"),)


class TemperaturaHoraria(Base):
    __tablename__ = "temperatura_horaria"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    estacion: Mapped[str] = mapped_column(String(40))
    fecha_hora: Mapped[datetime] = mapped_column(UTCDateTime)
    temp_c: Mapped[float] = mapped_column(Numeric(5, 2))
    __table_args__ = (UniqueConstraint("estacion", "fecha_hora", name="uq_temp_estacion_hora"),)


class ResultadoCargabilidad(Base):
    __tablename__ = "resultado_cargabilidad"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    transformador_id: Mapped[int] = mapped_column(ForeignKey("transformador.id"), index=True)
    periodo: Mapped[str] = mapped_column(String(7), index=True)
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"))
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    potencia_kva: Mapped[float] = mapped_column(Numeric(8, 2))
    num_clientes: Mapped[int]
    energia_facturada_kwh: Mapped[float] = mapped_column(Numeric(12, 2))
    fu_max: Mapped[float] = mapped_column(Numeric(8, 4))
    fu_medio: Mapped[float] = mapped_column(Numeric(8, 4))
    horas_sobre_100: Mapped[int]
    k_medio: Mapped[float | None] = mapped_column(Numeric(8, 4))
    punto_caliente_max_c: Mapped[float | None] = mapped_column(Numeric(6, 2))
    faa_equivalente: Mapped[float | None] = mapped_column(Numeric(18, 4))
    perdida_vida_horas: Mapped[float | None] = mapped_column(Numeric(18, 3))
    perdida_vida_pct: Mapped[float | None] = mapped_column(Numeric(16, 5))
    confianza: Mapped[str] = mapped_column(String(12))  # MEDIDO, CALIBRADO, ESTIMADO
    banda: Mapped[str] = mapped_column(String(20), index=True)
    sobrecarga_confirmada: Mapped[bool] = mapped_column(Boolean, default=False)
    requiere_medicion_campo: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo_medicion: Mapped[str | None] = mapped_column(String(300))
    sugerencia: Mapped[str | None] = mapped_column(Text)
    curva_dia_tipico: Mapped[list[float] | None] = mapped_column(JSON)  # 24 valores kVA (día de máxima)
    curva_dia_max: Mapped[list[float] | None] = mapped_column(JSON)
    calculado_en: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    __table_args__ = (UniqueConstraint("transformador_id", "periodo", name="uq_carga_trafo_periodo"),)


class IndiceRiesgo(Base):
    __tablename__ = "indice_riesgo"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    transformador_id: Mapped[int] = mapped_column(ForeignKey("transformador.id"), index=True)
    fecha_calculo: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, index=True)
    periodo: Mapped[str] = mapped_column(String(7), index=True)
    zona_id: Mapped[int | None] = mapped_column(ForeignKey("zona.id"), index=True)
    alimentador_id: Mapped[int | None] = mapped_column(ForeignKey("alimentador.id"))
    probabilidad: Mapped[float] = mapped_column(Numeric(6, 2))  # 0-100
    consecuencia: Mapped[float] = mapped_column(Numeric(6, 2))  # 0-100
    nivel_probabilidad: Mapped[int]  # 1-5
    nivel_consecuencia: Mapped[int]  # 1-5
    riesgo: Mapped[float] = mapped_column(Numeric(8, 2))  # 1-25
    banda: Mapped[str] = mapped_column(String(10))  # BAJO, MEDIO, ALTO, CRITICO
    banda_anterior: Mapped[str | None] = mapped_column(String(10))
    metodo: Mapped[str] = mapped_column(String(20), default="REGLAS")
    explicacion: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("transformador_id", "periodo", name="uq_riesgo_trafo_periodo"),)


class FactorRiesgo(Base):
    __tablename__ = "factor_riesgo"
    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    indice_id: Mapped[int] = mapped_column(ForeignKey("indice_riesgo.id"), index=True)
    factor: Mapped[str] = mapped_column(String(40))
    aporta_a: Mapped[str] = mapped_column(String(15))  # PROBABILIDAD, CONSECUENCIA
    valor: Mapped[Any] = mapped_column(JSON)
    puntaje: Mapped[float] = mapped_column(Numeric(6, 2))  # 0-100
    peso: Mapped[float] = mapped_column(Numeric(6, 3))
    aporte: Mapped[float] = mapped_column(Numeric(6, 2))
    explicacion: Mapped[str] = mapped_column(Text)
