"""Ejecutor Celery + beat (instalación en contenedores Linux con Redis).

En Windows Server se usa el programador nativo (app/tasks/programador.py); ambos leen el mismo calendario.
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings
from app.tasks import tareas
from app.tasks.calendario import CALENDARIO

s = get_settings()
celery = Celery("gestion", broker=s.redis_url, backend=s.redis_url)

for _ident, _funcion, _campos, _desc in CALENDARIO:
    celery.task(name=f"app.tasks.tareas.{_funcion}")(getattr(tareas, _funcion))

celery.conf.update(
    timezone=s.zona_horaria,
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=3600,
    beat_schedule={ident: {"task": f"app.tasks.tareas.{funcion}", "schedule": crontab(**campos)}
                   for ident, funcion, campos, _d in CALENDARIO},
)
