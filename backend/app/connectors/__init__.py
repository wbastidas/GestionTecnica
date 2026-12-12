"""Fábrica de conectores según configuración (simulado o real)."""
from __future__ import annotations

from app.config import get_settings


def sig(variante: int = 0):
    if get_settings().conector_sig == "real":
        from app.connectors.reales.sig_geodatabase import SigGeodatabase

        return SigGeodatabase()
    from app.connectors.simulado.conectores import SigSimulado

    return SigSimulado(variante)


def ot():
    if get_settings().conector_ot == "real":
        from app.connectors.reales.servicios_web import OTRest

        return OTRest()
    from app.connectors.simulado.conectores import OTSimulado

    return OTSimulado()


def adms():
    if get_settings().conector_adms == "real":
        from app.connectors.reales.servicios_web import AdmsRest

        return AdmsRest()
    from app.connectors.simulado.conectores import AdmsSimulado

    return AdmsSimulado()


def hunter():
    if get_settings().conector_hunter == "real":
        from app.connectors.reales.servicios_web import HunterRest

        return HunterRest()
    from app.connectors.simulado.conectores import HunterSimulado

    return HunterSimulado()


def comercial():
    if get_settings().conector_comercial == "real":
        from app.connectors.reales.servicios_web import ComercialRest

        return ComercialRest()
    from app.connectors.simulado.conectores import ComercialSimulado

    return ComercialSimulado()
