"""Evaluación térmica según IEEE C57.91-2011 (cláusula 7) / IEC 60076-7.

Modelo de punto caliente con paso horario:
  ΔθTO,U = ΔθTO,R · [(K²·R + 1)/(R + 1)]^n          elevación última del aceite superior
  ΔθTO(t) = ΔθTO,i + (ΔθTO,U − ΔθTO,i)·(1 − e^(−Δt/τTO))
  ΔθH = ΔθH,R · K^(2m)                               gradiente del punto caliente (τw ≪ 1 h)
  θH = θA + ΔθTO + ΔθH
  FAA = exp(15000/383 − 15000/(θH + 273))            factor de envejecimiento acelerado (110 °C ref.)
  FEQA = Σ FAA·Δt / Σ Δt ; pérdida de vida = FEQA·t / vida normal (180 000 h)
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ParamTermicos:
    elevacion_aceite_nominal_c: float = 55.0
    gradiente_punto_caliente_c: float = 25.0
    relacion_perdidas_r: float = 4.5
    exponente_n: float = 0.8
    exponente_m: float = 0.8
    tau_aceite_h: float = 3.0
    vida_normal_h: float = 180000.0
    punto_caliente_referencia_c: float = 110.0

    @classmethod
    def desde(cls, d: dict, perdidas_vacio: float | None = None, perdidas_carga: float | None = None):
        p = cls(**{k: float(v) for k, v in d.items() if k in cls.__dataclass_fields__})
        if perdidas_vacio and perdidas_carga and perdidas_vacio > 0:
            p.relacion_perdidas_r = float(perdidas_carga) / float(perdidas_vacio)
        return p


@dataclass
class ResultadoTermico:
    punto_caliente_c: list[float]
    faa: list[float]
    punto_caliente_max_c: float
    feqa: float
    perdida_vida_horas: float
    perdida_vida_pct: float


def faa(theta_h: float) -> float:
    return math.exp(15000.0 / 383.0 - 15000.0 / (theta_h + 273.0))


def evaluar(k_carga: list[float], temp_amb: list[float], p: ParamTermicos, dt_h: float = 1.0) -> ResultadoTermico:
    """k_carga: carga en p.u. de la nominal por hora; temp_amb: °C por hora (misma longitud)."""
    if len(k_carga) != len(temp_amb):
        raise ValueError("Las series de carga y temperatura deben tener la misma longitud")
    if not k_carga:
        return ResultadoTermico([], [], 0.0, 0.0, 0.0, 0.0)
    r, n, m = p.relacion_perdidas_r, p.exponente_n, p.exponente_m
    a = 1 - math.exp(-dt_h / p.tau_aceite_h)

    def ultima(k: float) -> float:
        return p.elevacion_aceite_nominal_c * ((k * k * r + 1) / (r + 1)) ** n

    # Condición inicial: régimen permanente con la carga media (evita un arranque en frío)
    k_med = sum(k_carga) / len(k_carga)
    d_to = ultima(k_med)
    hs, fs = [], []
    for k, ta in zip(k_carga, temp_amb, strict=False):
        k = max(k, 0.0)
        d_to = d_to + (ultima(k) - d_to) * a
        d_h = p.gradiente_punto_caliente_c * k ** (2 * m)
        th = ta + d_to + d_h
        hs.append(round(th, 2))
        fs.append(faa(th))
    feqa = sum(fs) / len(fs)
    horas = len(fs) * dt_h
    perdida_h = feqa * horas
    return ResultadoTermico(hs, fs, max(hs), feqa, perdida_h, 100.0 * perdida_h / p.vida_normal_h)
