"""Pruebas de reglas de negocio puras."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.core.utilidades import distancia_m, enmascarar, punto_en_poligono
from app.services import interprete, riesgo, termico


def test_termico_carga_nominal_envejecimiento_unitario():
    p = termico.ParamTermicos()
    # Con 110 °C de punto caliente el factor de envejecimiento es 1 (IEEE C57.91)
    assert termico.faa(110) == pytest.approx(1.0, rel=1e-6)
    r = termico.evaluar([1.0] * 24, [30.0] * 24, p)
    assert 0.3 < r.feqa < 3
    sobre = termico.evaluar([1.5] * 24, [32.0] * 24, p)
    assert sobre.feqa > r.feqa * 5
    assert sobre.punto_caliente_max_c > r.punto_caliente_max_c


def test_interprete_plantilla_del_documento():
    texto = ("*TIPO:* Sin energía sector\n*NOMBRE:* Persona de prueba\n*DIRECCION:* Cdla. Las Piñas calle 5\n"
             "*REFERENCIA:* frente a la escuela\n*CIUDAD:* Milagro\n*TELEFONO:* 0991234567\n"
             "*DESCRIPCION:* todo el sector sin luz, hay una persona de la tercera edad con oxígeno")
    it = interprete.interpretar(texto, ["cable caido"], ["tercera edad", "oxigeno"])
    assert it.metodo == "PLANTILLA" and it.es_reporte
    assert it.tipo == "SIN_ENERGIA_SECTORIAL"
    assert it.vulnerable and it.prioridad == 1
    assert it.telefono == "0991234567"


def test_interprete_texto_libre_y_conversacion():
    it = interprete.interpretar("cable caido en la av. Chirijos y García Moreno, está chisporroteando",
                                ["cable caido", "chisporroteo"], [])
    assert it.tipo == "CABLE_CAIDO" and it.prioridad == 1
    assert not interprete.interpretar("ok gracias compañero", [], []).es_reporte


def test_termografia_neta():
    assert riesgo.clasificar_neta(2, "SIMILAR") == 1
    assert riesgo.clasificar_neta(10, "SIMILAR") == 2
    assert riesgo.clasificar_neta(20, "SIMILAR") == 4
    assert riesgo.clasificar_neta(45, "AMBIENTE") == 4


def test_utilidades():
    assert distancia_m(-2.134, -79.594, -2.134, -79.594) == 0
    assert 1100 < distancia_m(-2.13, -79.59, -2.14, -79.59) < 1120
    assert punto_en_poligono(0.5, 0.5, [[0, 0], [0, 1], [1, 1], [1, 0]])
    assert not punto_en_poligono(2, 2, [[0, 0], [0, 1], [1, 1], [1, 0]])
    assert enmascarar("0991234567") == "09*****567"


def test_recargos_horas_extras(db):
    from app.services.horas_extras import recargos

    # Martes 8 dic 2026 (laborable): 16:30–20:00 hora local → suplementarias 50 %
    tz = timezone.utc
    s50, s100 = recargos(db, datetime(2026, 12, 8, 21, 30, tzinfo=tz), datetime(2026, 12, 9, 1, 0, tzinfo=tz))
    assert s50 == pytest.approx(3.5) and s100 == 0
    # Domingo 6 dic 2026 → extraordinarias 100 %
    s50, s100 = recargos(db, datetime(2026, 12, 6, 15, 0, tzinfo=tz), datetime(2026, 12, 6, 18, 0, tzinfo=tz))
    assert s100 == pytest.approx(3.0) and s50 == 0
