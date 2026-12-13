"""Programador nativo de tareas (reemplaza a Celery + Redis en Windows Server).

Se instala como servicio de Windows (infra/windows/servicios/gt-programador.xml) y ejecuta las funciones de
app/tasks/tareas.py según app/tasks/calendario.py.

    python -m app.tasks.programador            # corre en primer plano (el servicio lo llama así)
    python -m app.tasks.programador --listar   # muestra el calendario y la próxima ejecución
    python -m app.tasks.programador --ahora sig_verificacion   # ejecuta una tarea una vez y sale

Garantías:
- Una sola instancia por servidor: bloqueo exclusivo de archivo (GT_PROGRAMADOR_BLOQUEO). Si el servicio se
  arranca dos veces, la segunda copia termina con código 3 sin ejecutar nada.
- Una ejecución a la vez por tarea (max_instances=1); si una tarea se atrasa, no se acumulan repeticiones
  (coalesce) y se ejecuta si el atraso es menor que misfire_grace_time.
- Las tareas corren en hilos; cada una abre su sesión de base de datos. Con SQLite, las escrituras esperan su
  turno (busy_timeout), por eso las tareas pesadas (cálculo mensual) están en horas sin usuarios.
- Más de un servidor de aplicación: ejecute el programador en UNO solo, o use Celery + Redis.
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path

log = logging.getLogger("programador")


class BloqueoInstancia:
    """Bloqueo exclusivo de un archivo, liberado por el sistema operativo si el proceso muere."""

    def __init__(self, ruta: str):
        self.ruta = Path(ruta)
        self._f = None

    def adquirir(self) -> bool:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.ruta, "a+")  # noqa: SIM115 - se mantiene abierto mientras viva el proceso
        try:
            if os.name == "nt":
                import msvcrt

                self._f.seek(0)
                msvcrt.locking(self._f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._f.close()
            self._f = None
            return False
        self._f.seek(0)
        self._f.truncate()
        self._f.write(str(os.getpid()))
        self._f.flush()
        return True

    def liberar(self) -> None:
        if self._f:
            try:
                if os.name == "nt":
                    import msvcrt

                    self._f.seek(0)
                    msvcrt.locking(self._f.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)
            finally:
                self._f.close()
                self._f = None


def _envolver(nombre: str, funcion):
    def correr():
        t0 = time.monotonic()
        try:
            r = funcion()
            log.info("tarea=%s estado=ok duracion_s=%.1f resultado=%s", nombre, time.monotonic() - t0, r)
        except Exception:  # noqa: BLE001 - una tarea fallida no detiene al programador
            log.exception("tarea=%s estado=error duracion_s=%.1f", nombre, time.monotonic() - t0)
    correr.__name__ = nombre
    return correr


def construir(bloqueante: bool = True):
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    from app.config import get_settings
    from app.tasks import tareas
    from app.tasks.calendario import CALENDARIO

    cfg = get_settings()
    clase = BlockingScheduler if bloqueante else BackgroundScheduler
    prog = clase(timezone=cfg.zona_horaria,
                 job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 15 * 60})
    for ident, funcion, campos, desc in CALENDARIO:
        disparador = CronTrigger(
            minute=campos.get("minute"), hour=campos.get("hour"), day=campos.get("day_of_month"),
            day_of_week=campos.get("day_of_week"), timezone=cfg.zona_horaria)
        prog.add_job(_envolver(funcion, getattr(tareas, funcion)), disparador, id=ident, name=desc,
                     replace_existing=True)
    return prog


def main(argv: list[str] | None = None) -> int:
    from app.config import get_settings

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser(description="Programador de tareas de Gestión Técnica")
    p.add_argument("--listar", action="store_true", help="Muestra el calendario y sale")
    p.add_argument("--ahora", metavar="TAREA", help="Ejecuta una tarea de app/tasks/tareas.py una vez y sale")
    a = p.parse_args(argv)

    if a.ahora:
        from app.tasks import tareas
        from app.tasks.calendario import CALENDARIO

        permitidas = {f for _i, f, _c, _d in CALENDARIO}
        if a.ahora not in permitidas:
            print(f"Tarea desconocida. Opciones: {', '.join(sorted(permitidas))}", file=sys.stderr)
            return 2
        print(getattr(tareas, a.ahora)())
        return 0

    if a.listar:
        prog = construir(bloqueante=False)
        prog.start(paused=True)
        for j in prog.get_jobs():
            print(f"{j.id:28} próxima: {j.next_run_time:%Y-%m-%d %H:%M %Z}  {j.name}")
        prog.shutdown(wait=False)
        return 0

    bloqueo = BloqueoInstancia(get_settings().programador_bloqueo)
    if not bloqueo.adquirir():
        log.error("Ya hay un programador en ejecución (bloqueo %s). Esta copia termina.", bloqueo.ruta)
        return 3
    prog = construir(bloqueante=True)

    def detener(*_):
        log.info("Deteniendo el programador…")
        prog.shutdown(wait=True)

    signal.signal(signal.SIGTERM, detener)
    signal.signal(signal.SIGINT, detener)
    if hasattr(signal, "SIGBREAK"):  # Windows: WinSW envía Ctrl+Break al detener el servicio
        signal.signal(signal.SIGBREAK, detener)
    log.info("Programador iniciado con %d tareas (zona %s)", len(prog.get_jobs()), get_settings().zona_horaria)
    try:
        prog.start()
    finally:
        bloqueo.liberar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
