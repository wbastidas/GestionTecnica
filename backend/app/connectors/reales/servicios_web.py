"""Conectores reales por servicios web (OT/comercial de CNEL, ADMS/SCADA, Hunter).

Las rutas y nombres de campos son PROVISIONALES: se ajustan cuando CNEL documente sus servicios
(preguntas abiertas de la sección 16). Todas las llamadas son de solo lectura (GET)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from app.config import get_settings
from app.connectors.base import EventoAdmsReg, MedicionHoraria, OTReg, PuntoGps


def _fecha(v: Any) -> datetime | None:
    if not v:
        return None
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


class _ClienteRest:
    def __init__(self, url: str, token: str, nombre: str):
        if not url:
            raise RuntimeError(f"Falta la URL del servicio {nombre}")
        self.http = httpx.Client(base_url=url.rstrip("/"), timeout=30,
                                 headers={"Authorization": f"Bearer {token}"} if token else {})

    def get(self, ruta: str, **params) -> Any:
        r = self.http.get(ruta, params={k: v for k, v in params.items() if v is not None})
        r.raise_for_status()
        return r.json()


class OTRest:
    nombre = "ot"

    def __init__(self):
        s = get_settings()
        self.c = _ClienteRest(s.ot_api_url, s.ot_api_token, "OT")

    @staticmethod
    def _reg(d: dict) -> OTReg:
        return OTReg(str(d["id"]), d.get("tipo", "OTRO"), d.get("area", "DISTRIBUCION"), d.get("estado", ""),
                     d.get("descripcion"), d.get("cuadrilla"), _fecha(d.get("fecha_asignacion")),
                     _fecha(d.get("fecha_inicio")), _fecha(d.get("fecha_fin")), d.get("poste"),
                     d.get("codigo_unico"), d.get("direccion"), d.get("latitud"), d.get("longitud"), d)

    def ots(self, desde, hasta, cuadrilla_codigo=None):
        datos = self.c.get("/ordenes", desde=desde.isoformat(), hasta=hasta.isoformat(), cuadrilla=cuadrilla_codigo)
        return [self._reg(d) for d in datos]

    def ot(self, id_origen):
        try:
            return self._reg(self.c.get(f"/ordenes/{id_origen}"))
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            raise


class AdmsRest:
    nombre = "adms"

    def __init__(self):
        s = get_settings()
        self.c = _ClienteRest(s.adms_api_url, s.adms_api_token, "ADMS")

    def medicion_cabecera(self, alimentador_codigo_sig, desde, hasta):
        datos = self.c.get(f"/alimentadores/{alimentador_codigo_sig}/medicion-horaria",
                           desde=desde.isoformat(), hasta=hasta.isoformat())
        return [MedicionHoraria(_fecha(d["fecha_hora"]), float(d["p_kw"]), float(d["q_kvar"])) for d in datos]

    def medicion_transformador(self, codigo_sig, desde, hasta):
        datos = self.c.get(f"/transformadores/{codigo_sig}/medicion-horaria",
                           desde=desde.isoformat(), hasta=hasta.isoformat())
        return [MedicionHoraria(_fecha(d["fecha_hora"]), float(d["p_kw"]), float(d["q_kvar"])) for d in datos]

    @staticmethod
    def _ev(d) -> EventoAdmsReg:
        return EventoAdmsReg(str(d["id"]), d.get("tipo", "SALIDA"), d.get("alimentador"), _fecha(d["inicio"]),
                             _fecha(d.get("fin")), d.get("descripcion"), d.get("operador"), d.get("acciones", []),
                             d.get("clientes_afectados"))

    def eventos(self, desde, hasta):
        return [self._ev(d) for d in self.c.get("/eventos", desde=desde.isoformat(), hasta=hasta.isoformat())]

    def salidas_activas(self):
        return [self._ev(d) for d in self.c.get("/eventos/activos")]


class HunterRest:
    nombre = "hunter"

    def __init__(self):
        s = get_settings()
        self.c = _ClienteRest(s.hunter_api_url, s.hunter_api_token, "Hunter")

    def recorrido(self, placa, desde, hasta):
        datos = self.c.get("/recorrido", placa=placa, desde=desde.isoformat(), hasta=hasta.isoformat())
        return [PuntoGps(_fecha(d["fecha_hora"]), float(d["lat"]), float(d["lon"]), float(d.get("velocidad", 0)),
                         d.get("evento")) for d in datos]


class ComercialRest:
    nombre = "comercial"

    def __init__(self):
        s = get_settings()
        self.c = _ClienteRest(s.comercial_api_url, s.comercial_api_token, "Comercial")

    def consumos(self, periodo):
        return [(str(d["codigo_unico"]), float(d["kwh"])) for d in self.c.get("/consumos", periodo=periodo)]

    def temperaturas(self, estacion, desde, hasta):
        datos = self.c.get("/clima/temperatura-horaria", estacion=estacion, desde=desde.isoformat(),
                           hasta=hasta.isoformat())
        return [(_fecha(d["fecha_hora"]), float(d["temp_c"])) for d in datos]
