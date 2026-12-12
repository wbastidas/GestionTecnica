"""Métricas para Prometheus: peticiones de la API y estado de conectores, lector de WhatsApp, alarmas e incidentes.

Se publican en /metrics, solo dentro de la red interna (Nginx no lo expone). Con varios procesos de uvicorn se usa el
modo multiproceso de prometheus_client (variable PROMETHEUS_MULTIPROC_DIR)."""
from __future__ import annotations

import os
import time

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import func, select

PETICIONES = Counter("gt_http_peticiones_total", "Peticiones HTTP atendidas por la API", ["metodo", "ruta", "estado"])
DURACION = Histogram("gt_http_duracion_segundos", "Duración de las peticiones HTTP", ["metodo", "ruta"],
                     buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10))


def ruta_plantilla(request) -> str:
    """Ruta con parámetros (/api/transformadores/{transformador_id}) para no crear una serie por cada id."""
    r = request.scope.get("route")
    return getattr(r, "path", None) or "sin_ruta"


def observar(request, estado: int, inicio: float) -> None:
    ruta = ruta_plantilla(request)
    if ruta in ("/metrics",):
        return
    PETICIONES.labels(request.method, ruta, str(estado)).inc()
    DURACION.labels(request.method, ruta).observe(time.perf_counter() - inicio)


class ColectorNegocio:
    """Valores leídos de la base en cada consulta de Prometheus (baratos: consultas agregadas con índice)."""

    def collect(self):
        from app.db import SessionLocal, ahora
        from app.models import AlarmaSig, ConectorEjecucion, EstadoLectorWhatsapp, Incidente, SyncEjecucion

        ultima = GaugeMetricFamily("gt_conector_ultima_ejecucion_timestamp", "Fin de la última lectura del conector",
                                   labels=["conector"])
        ok = GaugeMetricFamily("gt_conector_ultima_ejecucion_ok", "1 si la última lectura del conector fue correcta",
                               labels=["conector"])
        fallas = GaugeMetricFamily("gt_conector_fallas_24h", "Lecturas fallidas del conector en 24 h", labels=["conector"])
        lector = GaugeMetricFamily("gt_lector_whatsapp_conectado", "1 si el último estado del lector es CONECTADO")
        latido = GaugeMetricFamily("gt_lector_whatsapp_ultimo_estado_timestamp", "Hora del último estado del lector")
        alarmas = GaugeMetricFamily("gt_alarmas_sig_abiertas", "Alarmas SIG sin cerrar", labels=["severidad", "vencida"])
        incidentes = GaugeMetricFamily("gt_incidentes_abiertos", "Incidentes sin cerrar", labels=["prioridad"])
        sync = GaugeMetricFamily("gt_sig_verificacion_ultima_ok_timestamp", "Fin de la última verificación SIG correcta")
        with SessionLocal() as db:
            ahora_ = ahora()
            for c, fin, correcto in db.execute(
                select(ConectorEjecucion.conector, ConectorEjecucion.fin, ConectorEjecucion.ok)
                .where(ConectorEjecucion.id.in_(select(func.max(ConectorEjecucion.id)).group_by(ConectorEjecucion.conector)))):
                ultima.add_metric([c], fin.timestamp() if fin else 0)
                ok.add_metric([c], 1 if correcto else 0)
            for c, n in db.execute(select(ConectorEjecucion.conector, func.count()).where(
                    ConectorEjecucion.ok.is_(False), ConectorEjecucion.inicio > ahora_.replace(microsecond=0) - _dia())
                    .group_by(ConectorEjecucion.conector)):
                fallas.add_metric([c], n)
            est = db.scalar(select(EstadoLectorWhatsapp).order_by(EstadoLectorWhatsapp.id.desc()).limit(1))
            lector.add_metric([], 1 if est is not None and est.estado == "CONECTADO" else 0)
            latido.add_metric([], est.fecha.timestamp() if est else 0)
            for sev, vencida, n in db.execute(
                select(AlarmaSig.severidad, AlarmaSig.plazo < ahora_, func.count())
                .where(AlarmaSig.estado != "CERRADA").group_by(AlarmaSig.severidad, AlarmaSig.plazo < ahora_)):
                alarmas.add_metric([sev, "si" if vencida else "no"], n)
            for prio, n in db.execute(select(Incidente.prioridad, func.count()).where(
                    Incidente.estado.not_in(["CERRADO", "DUPLICADO", "IMPROCEDENTE"])).group_by(Incidente.prioridad)):
                incidentes.add_metric([str(prio)], n)
            fin_sync = db.scalar(select(func.max(SyncEjecucion.fin)).where(SyncEjecucion.estado == "OK"))
            sync.add_metric([], fin_sync.timestamp() if fin_sync else 0)
        yield from (ultima, ok, fallas, lector, latido, alarmas, incidentes, sync)


def _dia():
    from datetime import timedelta

    return timedelta(hours=24)


def exponer() -> tuple[bytes, str]:
    registro = CollectorRegistry()
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import multiprocess

        multiprocess.MultiProcessCollector(registro)
    else:
        registro.register(PETICIONES)
        registro.register(DURACION)
    registro.register(ColectorNegocio())
    return generate_latest(registro), CONTENT_TYPE_LATEST
