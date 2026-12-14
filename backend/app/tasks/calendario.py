"""Horario único de las tareas programadas (zona horaria GT_ZONA_HORARIA, por defecto America/Guayaquil).

Cada entrada: (identificador, nombre de la función en app/tasks/tareas.py, campos tipo cron, descripción).
Los campos usan los nombres de cron: minute, hour, day_of_month (día del mes) y day_of_week.
Los leen el programador nativo (Windows) y Celery beat (Linux), así el horario nunca diverge entre instalaciones.
"""
from __future__ import annotations

CALENDARIO: list[tuple[str, str, dict[str, str | int], str]] = [
    ("sig-verificacion", "sig_verificacion", {"hour": 2, "minute": 0},
     "1B: verificación nocturna contra el SIG (ArcGIS/Oracle)"),
    ("sig-escalamiento", "escalar_alarmas", {"minute": 10}, "1B: escalamiento de alarmas, cada hora"),
    ("ot", "sincronizar_ot", {"minute": "*/15"}, "Copia local de órdenes de trabajo (solo lectura)"),
    ("adms", "sincronizar_adms", {"minute": "*/5"}, "Copia local de eventos del ADMS (solo lectura)"),
    ("cargabilidad-riesgo", "calculo_mensual", {"day_of_month": 2, "hour": 3, "minute": 0},
     "Módulos 2 y 3: cálculo del mes cerrado"),
    ("horas-extras", "horas_extras_del_dia", {"hour": 23, "minute": 40},
     "Módulo 5: solicitudes con la evidencia del día"),
    ("lector-whatsapp", "vigilar_lector", {"minute": "*/5"}, "Módulo 6: vigilancia del lector de WhatsApp"),
    ("conservacion-datos", "conservar_datos_personales", {"hour": 3, "minute": 30},
     "Protección de datos: anonimiza contactos vencidos"),
    ("contratacion-vencimientos", "contratacion_vencimientos", {"hour": 7, "minute": 10},
     "Contratación pública: etapas vencidas"),
    ("bd-mantenimiento", "mantener_base", {"hour": 4, "minute": 20},
     "Base de datos: estadísticas del planificador (SQLite PRAGMA optimize)"),
]
