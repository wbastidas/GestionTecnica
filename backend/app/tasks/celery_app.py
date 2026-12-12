"""Tareas programadas (Celery + beat). Zona horaria America/Guayaquil."""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

s = get_settings()
celery = Celery("gestion", broker=s.redis_url, backend=s.redis_url, include=["app.tasks.tareas"])
celery.conf.update(
    timezone=s.zona_horaria,
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=3600,
    beat_schedule={
        # 1B: verificación programada contra el SIG (nocturna)
        "sig-verificacion": {"task": "app.tasks.tareas.sig_verificacion", "schedule": crontab(hour=2, minute=0)},
        "sig-escalamiento": {"task": "app.tasks.tareas.escalar_alarmas", "schedule": crontab(minute=10)},
        # Copias locales de los sistemas externos (solo lectura)
        "ot": {"task": "app.tasks.tareas.sincronizar_ot", "schedule": crontab(minute="*/15")},
        "adms": {"task": "app.tasks.tareas.sincronizar_adms", "schedule": crontab(minute="*/5")},
        # Módulos 2 y 3: cálculo mensual del mes cerrado
        "cargabilidad-riesgo": {"task": "app.tasks.tareas.calculo_mensual",
                                "schedule": crontab(day_of_month=2, hour=3, minute=0)},
        # Módulo 5: solicitudes armadas con la evidencia del día
        "horas-extras": {"task": "app.tasks.tareas.horas_extras_del_dia", "schedule": crontab(hour=23, minute=40)},
        # Módulo 6: vigilancia del lector de WhatsApp
        "lector-whatsapp": {"task": "app.tasks.tareas.vigilar_lector", "schedule": crontab(minute="*/5")},
        # Protección de datos: anonimiza contactos de incidentes cerrados fuera del plazo de conservación
        "conservacion-datos": {"task": "app.tasks.tareas.conservar_datos_personales",
                               "schedule": crontab(hour=3, minute=30)},
        # Contratación pública: etapas vencidas según el cronograma de cada proceso
        "contratacion-vencimientos": {"task": "app.tasks.tareas.contratacion_vencimientos",
                                      "schedule": crontab(hour=7, minute=10)},
    },
)
