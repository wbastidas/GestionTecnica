"""Tareas en segundo plano. Cada una abre su propia sesión y registra su resultado.

Son funciones Python comunes, sin dependencia del ejecutor: las corre el programador nativo
(app/tasks/programador.py, servicio de Windows) o Celery beat (app/tasks/celery_app.py, contenedores Linux).
El horario de cada una está en app/tasks/calendario.py. Para agregar una tarea: escriba la función aquí y
agréguela al calendario; ambos ejecutores la toman de allí. Toda tarea debe ser idempotente (se puede
repetir sin duplicar efectos) porque tras un corte el programador la vuelve a correr."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import func, or_, select

from app.config import get_settings
from app.core import auditoria, parametros
from app.core.utilidades import a_local, notificar, usuarios_con_rol
from app.db import SessionLocal, ahora
from app.models import EstadoLectorWhatsapp, Incidente, MensajeCrudo, Secuencia, Usuario
from app.services import cargabilidad, contratacion, horas_extras, ingesta, riesgo, sig_sync

log = logging.getLogger("tareas")


def _sistema(db):
    return db.scalar(select(Usuario).where(Usuario.username == "sistema"))


def sig_verificacion() -> dict:
    with SessionLocal() as db:
        ej = sig_sync.ejecutar(db, "PROGRAMADA", _sistema(db))
        db.commit()
        return {"id": ej.id, "estado": ej.estado, "alarmas": ej.alarmas_creadas}


def escalar_alarmas() -> int:
    with SessionLocal() as db:
        n = sig_sync.escalar_vencidas(db)
        db.commit()
        return n


def sincronizar_ot() -> int:
    with SessionLocal() as db:
        n = ingesta.sincronizar_ot(db, ahora() - timedelta(days=2), ahora() + timedelta(hours=12))
        db.commit()
        return n


def sincronizar_adms() -> int:
    with SessionLocal() as db:
        n = ingesta.sincronizar_adms(db, ahora() - timedelta(hours=6), ahora())
        db.commit()
        return n


def _mes_anterior(hoy: date) -> str:
    return (hoy.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def calculo_mensual(periodo: str | None = None) -> dict:
    periodo = periodo or _mes_anterior(a_local(ahora()).date())
    with SessionLocal() as db:
        datos = ingesta.cargar_datos_carga(db, periodo)
        db.commit()
        c = cargabilidad.calcular(db, periodo)
        db.commit()
        r = riesgo.calcular(db, periodo)
        auditoria.registrar(db, "CALCULO_MENSUAL", usuario=_sistema(db), detalle={"periodo": periodo})
        db.commit()
        return {"datos": datos, "cargabilidad": c.get("bandas"), "riesgo": r.get("bandas")}


def horas_extras_del_dia(dia: str | None = None) -> int:
    d = date.fromisoformat(dia) if dia else a_local(ahora()).date()
    with SessionLocal() as db:
        n = horas_extras.generar_automatico(db, d)
        db.commit()
        return n


def vigilar_lector() -> str:
    """Si el lector deja de reportar, se alerta (una vez por caída)."""
    with SessionLocal() as db:
        if not get_settings().whatsapp_lee_web:
            # Solo WhatsApp Business: Meta llama al webhook cuando hay mensajes; no hay latido que vigilar
            alerta = _sin_mensajes(db)
            db.commit()
            return "alerta sin mensajes" if alerta else "ok"
        limite = parametros.obtener(db, "inc.lector_sin_latido_min")
        ult = db.scalar(select(EstadoLectorWhatsapp).order_by(EstadoLectorWhatsapp.id.desc()).limit(1))
        if ult is None or ult.estado == "SIN_LATIDO":
            return "sin cambios"
        if ahora() - ult.fecha > timedelta(minutes=limite):
            db.add(EstadoLectorWhatsapp(estado="SIN_LATIDO", detalle=f"Sin latido desde {a_local(ult.fecha):%H:%M}"))
            notificar(db, usuarios_con_rol(db, "ADMIN") + usuarios_con_rol(db, "OPERADOR"),
                      "Lector de WhatsApp sin latido",
                      "Los reportes de los grupos de WhatsApp no están entrando. Revise el equipo del lector.",
                      "/incidentes/lector", "ERROR")
            db.commit()
            return "alerta"
        if ult.estado == "CONECTADO" and _sin_mensajes(db):
            db.commit()
            return "alerta sin mensajes"
        return "ok"


def _sin_mensajes(db) -> bool:
    """Prueba diaria del lector: conectado pero sin mensajes nuevos suele indicar que WhatsApp Web cambió su página
    y los selectores ya no encuentran los mensajes. Se avisa como máximo una vez al día."""
    horas = parametros.obtener(db, "inc.lector_sin_mensajes_h")
    ultimo = db.scalar(select(func.max(MensajeCrudo.recibido_en)).where(MensajeCrudo.origen == "WHATSAPP"))
    primero = db.scalar(select(func.min(EstadoLectorWhatsapp.fecha)))
    referencia = ultimo or primero
    if referencia is None or ahora() - referencia < timedelta(hours=horas):
        return False
    marca = db.get(Secuencia, "alerta_lector_sin_mensajes")
    if marca and ahora().timestamp() - marca.valor < 86400:
        return False
    if marca is None:
        marca = Secuencia(clave="alerta_lector_sin_mensajes", valor=0)
        db.add(marca)
    marca.valor = int(ahora().timestamp())
    if get_settings().whatsapp_lee_web:
        texto = (f"El lector está conectado pero no ha leído mensajes en {horas} h. Verifique que los grupos tengan "
                 "actividad y, si la tienen, ajuste los selectores (docs/lector-whatsapp.md).")
    else:
        texto = (f"No llegan mensajes de WhatsApp Business desde hace {horas} h. Revise en Meta que el webhook siga "
                 "suscrito y que el secreto de la aplicación no haya cambiado (docs/lector-whatsapp.md).")
    notificar(db, usuarios_con_rol(db, "ADMIN"), "WhatsApp sin mensajes nuevos", texto, "/incidentes/lector", "ERROR")
    return True


def conservar_datos_personales() -> int:
    """Anonimiza el contacto del reclamante de los incidentes cerrados hace más del plazo de conservación."""
    with SessionLocal() as db:
        dias = int(parametros.obtener(db, "datos.conservacion_contacto_dias") or 0)
        if dias <= 0:
            return 0
        limite = ahora() - timedelta(days=dias)
        n = 0
        for inc in db.scalars(select(Incidente).where(Incidente.cerrado_en < limite, or_(
                Incidente.telefono.is_not(None), Incidente.reclamante_nombre.is_not(None))).limit(5000)):
            inc.telefono, inc.reclamante_nombre = None, None
            n += 1
        if n:
            auditoria.registrar(db, "DATOS_ANONIMIZAR", usuario=_sistema(db), entidad="incidente",
                                detalle={"incidentes": n, "cerrados_antes_de": limite.isoformat(), "plazo_dias": dias})
        db.commit()
        return n


def contratacion_vencimientos() -> int:
    """Avisa a los responsables de procesos de contratación con la etapa actual vencida."""
    with SessionLocal() as db:
        n = contratacion.avisar_vencidas(db)
        db.commit()
        return n


def mantener_base() -> str:
    """Mantenimiento nocturno liviano de la base de datos.

    SQLite no recalcula solo las estadísticas que usa para elegir índices; con tablas que crecen (incidentes,
    mensajes, auditoría) el planificador puede preferir un índice peor. PRAGMA optimize las actualiza solo donde
    hace falta y tarda segundos. MariaDB y PostgreSQL mantienen sus estadísticas por su cuenta."""
    from sqlalchemy import text

    from app.db import get_engine

    motor = get_engine()
    if motor.dialect.name != "sqlite":
        return "sin cambios"
    with motor.connect() as c:
        c.exec_driver_sql("PRAGMA optimize=0x10002")
        c.execute(text("PRAGMA wal_checkpoint(PASSIVE)"))
    log.info("Mantenimiento de SQLite: estadísticas actualizadas")
    return "optimizado"
