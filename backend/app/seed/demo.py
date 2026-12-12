"""Datos de DEMOSTRACIÓN (ficticios) para desarrollo: personal, cuadrillas, usuarios de prueba,
carga inicial del SIG simulado, OT, ADMS, consumos y cálculos.

Uso: python -m app.seed.demo   (no se ejecuta en producción)"""
from __future__ import annotations

import logging
import sys
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.connectors.simulado.mundo import mundo
from app.db import SessionLocal, ahora
from app.models import AsignacionMaterial, CatalogoMaterial, Cuadrilla, Persona, SyncEjecucion, Usuario, Zona
from app.seed.base import asignar, sembrar_base

log = logging.getLogger("seed")

USUARIOS = [
    # username, nombre, roles, ámbito (nivel, código de zona o None)
    ("admin", "Administrador del sistema", ["ADMIN"], [("UN", None)]),
    ("admin2", "Administrador suplente", ["ADMIN"], [("UN", None)]),
    ("director", "Director de Distribución (demo)", ["DIRECTOR"], [("UN", None)]),
    ("jefe.milagro", None, ["JEFE"], [("ZONA", "MIL-U")]),
    ("jefe.naranjito", None, ["JEFE"], [("ZONA", "NAR")]),
    ("jefe.yaguachi", "Jefe de zona Yaguachi (demo)", ["JEFE"], [("ZONA", "YAG")]),
    ("operador1", None, ["OPERADOR"], [("UN", None)]),
    ("operador2", None, ["OPERADOR"], [("UN", None)]),
    ("bodega1", None, ["BODEGUERO"], [("UN", None)]),
    ("bodega2", None, ["BODEGUERO"], [("UN", None)]),
    ("taller1", None, ["TALLER"], [("UN", None)]),
    ("sig1", "Analista SIG (demo)", ["ANALISTA_SIG"], [("UN", None)]),
    ("sig2", "Analista SIG 2 (demo)", ["ANALISTA_SIG"], [("UN", None)]),
    ("comercial1", "Analista comercial (demo)", ["COMERCIAL"], [("UN", None)]),
    ("seguridad1", None, ["SEGURIDAD"], [("UN", None)]),
    ("guardia.alfa3", "ALFA 3 – Subestación Sur (demo)", ["GUARDIA"], [("UN", None)]),
    ("auditor1", "Auditor (demo)", ["AUDITOR"], [("UN", None)]),
    ("planificacion1", "Planificación (demo)", ["PLANIFICACION"], [("UN", None)]),
    ("th1", "Talento Humano (demo)", ["TALENTO_HUMANO"], [("UN", None)]),
    ("compras1", "Analista de compras públicas 1 (demo)", ["CONTRATACION"], [("UN", None)]),
    ("compras2", "Analista de compras públicas 2 (demo)", ["CONTRATACION"], [("UN", None)]),
]


def sembrar_demo(db: Session, dias_ot: int = 7, calcular: bool = True) -> None:
    if get_settings().es_produccion:
        raise RuntimeError("Los datos de demostración no se cargan en producción")
    sembrar_base(db)
    db.commit()
    m = mundo()
    # 1. Carga inicial del SIG (crea zonas, red, transformadores y clientes)
    from app.services import sig_sync

    if not db.scalar(select(SyncEjecucion.id).where(SyncEjecucion.tipo == "INICIAL", SyncEjecucion.estado == "OK")):
        sig_sync.ejecutar(db, "INICIAL")
    zonas = {z.codigo: z for z in db.scalars(select(Zona))}
    for zm in m.zonas:
        z = zonas[zm.codigo]
        z.nombre, z.base_lat, z.base_lon = zm.nombre, zm.base[0], zm.base[1]
    # 2. Cuadrillas y personal
    cuads = {}
    for c in m.cuadrillas:
        cu = db.scalar(select(Cuadrilla).where(Cuadrilla.codigo == c.codigo))
        if cu is None:
            cu = Cuadrilla(codigo=c.codigo, nombre=c.nombre, zona_id=zonas[c.zona].id, vehiculo_placa=c.placa,
                           tipo=c.tipo)
            db.add(cu)
            db.flush()
        cuads[c.codigo] = cu
    personas_por_user = {}
    for p in m.personas:
        per = db.scalar(select(Persona).where(Persona.cedula == p.cedula))
        if per is None:
            per = Persona(cedula=p.cedula, nombres=p.nombres, cargo=p.cargo, area=p.area, telefono=p.telefono,
                          cuadrilla_id=cuads[p.cuadrilla].id if p.cuadrilla else None, zona_id=zonas[p.zona].id)
            db.add(per)
            db.flush()
        personas_por_user[p.username] = per
    db.flush()
    # 3. Usuarios de prueba
    def usuario(username, nombre):
        u = db.scalar(select(Usuario).where(Usuario.username == username))
        if u is None:
            per = personas_por_user.get(username)
            u = Usuario(username=username, nombre=nombre or (per.nombres if per else username),
                        email=f"{username}@ejemplo.invalid", persona_id=per.id if per else None)
            db.add(u)
            db.flush()
        return u

    creados = {}
    for username, nombre, roles, ambitos in USUARIOS:
        u = usuario(username, nombre)
        asignar(db, u, roles, [(n, zonas[c].id if c else None) for n, c in ambitos])
        creados[username] = u
    for c in m.cuadrillas:
        for rol in ("jefe", "liniero1", "liniero2"):
            u = usuario(f"{c.codigo.lower()}.{rol}", None)
            roles = ["CUADRILLA"] + (["COMERCIAL"] if c.tipo == "COMERCIAL" else [])
            asignar(db, u, roles, [("ZONA", zonas[c.zona].id)])
            jefe_zona = {"MIL-U": "jefe.milagro", "NAR": "jefe.naranjito", "YAG": "jefe.yaguachi"}[c.zona]
            u.jefe_id = creados[jefe_zona].id
    for j in ("jefe.milagro", "jefe.naranjito", "jefe.yaguachi"):
        creados[j].jefe_id = creados["director"].id
    for u in ("operador1", "operador2", "taller1", "seguridad1", "bodega1", "bodega2"):
        creados[u].jefe_id = creados["jefe.milagro"].id
    for u in ("compras1", "compras2"):
        creados[u].jefe_id = creados["director"].id
    # Material entregado por bodega a las cuadrillas
    if not db.scalar(select(AsignacionMaterial.id).limit(1)):
        for cu in cuads.values():
            for cod, cant in (("MAT-FUS-K10", 30), ("MAT-FUS-K15", 20), ("MAT-PARR-10", 10), ("MAT-CONECT", 60),
                              ("MAT-VARILLA", 6), ("MAT-CABLE-T", 60), ("MAT-COND-2", 300), ("MAT-MEDIDOR", 20)):
                mat = db.scalar(select(CatalogoMaterial).where(CatalogoMaterial.codigo == cod))
                db.add(AsignacionMaterial(cuadrilla_id=cu.id, material_id=mat.id, cantidad=cant,
                                          entregado_por=creados["bodega1"].id))
    db.commit()
    # 4. OT, ADMS y datos para cargabilidad
    from app.services import cargabilidad, ingesta, riesgo

    hoy = ahora()
    ingesta.sincronizar_ot(db, hoy - timedelta(days=dias_ot), hoy)
    ingesta.sincronizar_adms(db, hoy - timedelta(days=dias_ot), hoy)
    ingesta.salidas_activas(db)
    if calcular:
        anterior = (hoy.replace(day=1) - timedelta(days=1))
        periodo = f"{anterior:%Y-%m}"
        ingesta.cargar_datos_carga(db, periodo)
        log.info("Cargabilidad %s: %s", periodo, cargabilidad.calcular(db, periodo))
        db.commit()
        log.info("Riesgo %s: %s", periodo, riesgo.calcular(db, periodo))
        db.commit()
    sembrar_incidentes(db, m, creados)
    db.commit()
    sembrar_contratacion(db)
    db.commit()
    # Horas extras armadas automáticamente con la evidencia de los últimos días
    from app.core.utilidades import a_local
    from app.models import SolicitudHE
    from app.services import horas_extras

    if not db.scalar(select(SolicitudHE.id).limit(1)):
        for d in range(1, min(dias_ot, 4)):
            horas_extras.generar_automatico(db, a_local(hoy).date() - timedelta(days=d))
            db.commit()
    log.info("Datos de demostración listos")


def sembrar_incidentes(db: Session, m, creados: dict) -> None:
    """Mensajes ficticios de WhatsApp de los últimos 3 días y avance de estados de los más antiguos."""
    from app.connectors.simulado import whatsapp
    from app.models import HistorialEstado, Incidente, MensajeCrudo
    from app.services import incidentes as srv

    if db.scalar(select(MensajeCrudo.id).where(MensajeCrudo.origen == "WHATSAPP").limit(1)):
        return
    hoy = ahora()
    for x in whatsapp.mensajes(m, hoy - timedelta(days=3), hoy - timedelta(minutes=20), 70):
        srv.recibir(db, origen="WHATSAPP", texto=x["texto"], fecha=x["fecha"], grupo=x["grupo"], remitente=x["remitente"])
    db.flush()
    cuads = {c.zona_id: c for c in db.scalars(select(Cuadrilla).where(Cuadrilla.tipo != "COMERCIAL"))}
    op = creados["operador1"].id
    for inc in db.scalars(select(Incidente).where(Incidente.estado == "NUEVO")):
        edad = hoy - inc.creado_en
        cu = cuads.get(inc.zona_id) or next(iter(cuads.values()))
        todos = [("VALIDADO", 6), ("ASIGNADO", 15), ("EN_CAMINO", 25), ("EN_SITIO", 55), ("RESUELTO", 110), ("CERRADO", 140)]
        if edad > timedelta(hours=30):
            pasos = todos
        elif edad > timedelta(hours=4):
            pasos = todos[:2 + inc.id % 4]  # asignado, en camino, en sitio o resuelto
        else:
            pasos = []
        anterior = inc.estado
        for estado, minutos in pasos:
            t = inc.creado_en + timedelta(minutes=minutos)
            setattr(inc, srv.CAMPO_FECHA[estado], t)
            if estado == "ASIGNADO":
                inc.cuadrilla_id = cu.id
            usuario = creados["operador2"].id if estado == "CERRADO" else op
            db.add(HistorialEstado(incidente_id=inc.id, estado_anterior=anterior, estado_nuevo=estado, usuario_id=usuario,
                                   comentario="Atendido (demo)" if estado == "RESUELTO" else None, fecha=t))
            anterior = estado
        inc.estado = anterior
        if anterior == "CERRADO":
            inc.motivo_cierre = "Atendido (demo)"


def completar_usuarios(db: Session) -> list[str]:
    """Crea los usuarios de prueba que falten en una demostración ya cargada (por ejemplo, los de un
    módulo nuevo) sin repetir el resto de la carga."""
    sembrar_base(db)
    zonas = {z.codigo: z.id for z in db.scalars(select(Zona))}
    nuevos = []
    for username, nombre, roles, ambitos in USUARIOS:
        if db.scalar(select(Usuario.id).where(Usuario.username == username)):
            continue
        if any(c and c not in zonas for _, c in ambitos):
            continue
        u = Usuario(username=username, nombre=nombre or username, email=f"{username}@ejemplo.invalid")
        db.add(u)
        db.flush()
        asignar(db, u, roles, [(n, zonas[c] if c else None) for n, c in ambitos])
        nuevos.append(username)
    director = db.scalar(select(Usuario).where(Usuario.username == "director"))
    if director:
        for u in db.scalars(select(Usuario).where(Usuario.username.in_(("compras1", "compras2")))):
            u.jefe_id = u.jefe_id or director.id
    db.flush()
    return nuevos


def sembrar_contratacion(db: Session) -> None:
    """Procesos de contratación ficticios en distintas etapas (solo si no hay ninguno)."""
    from types import SimpleNamespace

    from app.models import ProcesoContratacion
    from app.services import contratacion as srv

    if db.scalar(select(ProcesoContratacion.id).limit(1)):
        return
    u1 = db.scalar(select(Usuario).where(Usuario.username == "compras1"))
    if u1 is None:
        return
    ctx = SimpleNamespace(usuario=u1, ip=None)
    ejemplos = [
        ("Adquisición de transformadores monofásicos de 25 kVA (demo)", "BIEN", "SUBASTA", 185000, None),
        ("Mantenimiento de redes de media tensión zona Naranjito (demo)", "OBRA", "LICITACION", 420000, None),
        ("Consultoría para estudio de pérdidas no técnicas (demo)", "CONSULTORIA", "CONSULTORIA", 60000, None),
        ("Compra de guantes dieléctricos clase 2 (demo)", "BIEN", "INFIMA", 4800, None),
        ("Repuestos para reconectadores no catalogados (demo)", "BIEN", "REGIMEN_ESPECIAL", 38000, 5),
        ("Reposición de postes derribados por temporal (demo)", "OBRA", "EMERGENCIA", 95000, None),
    ]
    for objeto, tipo, proc, monto, categoria in ejemplos:
        srv.crear(db, ctx, {"objeto": objeto, "tipo_objeto": tipo, "procedimiento": proc,
                            "presupuesto_referencial": monto, "categoria_especial": categoria,
                            "unidad_requirente": "Dirección de Distribución (demo)", "cpc": "4621100"})
    db.flush()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    with SessionLocal() as s:
        if "--forzar" not in sys.argv and s.scalar(select(Usuario.id).where(Usuario.username == "admin")):
            nuevos = completar_usuarios(s)
            sembrar_contratacion(s)
            s.commit()
            log.info("Los datos de demostración ya estaban cargados (use --forzar para repetir); usuarios nuevos: %s",
                     ", ".join(nuevos) or "ninguno")
        else:
            sembrar_demo(s, calcular="--sin-calculos" not in sys.argv)
