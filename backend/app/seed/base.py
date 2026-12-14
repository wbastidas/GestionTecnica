"""Datos iniciales: roles, permisos, parámetros, catálogos (de EJEMPLO) y usuario de sistema.

IMPORTANTE: el catálogo de estructuras, materiales y actividades incluido es FICTICIO, solo para
desarrollo. El catálogo homologado real de CNEL EP se carga con el importador de Excel
(POST /api/admin/catalogos/{tipo}/importar)."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.simulado.mundo import CURVAS_BASE, curva
from app.core import parametros
from app.models import (
    Ambito,
    CatalogoActividad,
    CatalogoEstructura,
    CatalogoMaterial,
    CatalogoPerdidas,
    CurvaTipo,
    Feriado,
    Permiso,
    Rol,
    RolPermiso,
    Secuencia,
    TipoIncidente,
    Usuario,
    UsuarioRol,
)
from app.security.permisos import ACTUALIZACIONES_ROLES, PERMISOS, ROLES
from app.services.interprete import TIPOS

INICIO = date(2020, 1, 1)

ESTRUCTURAS = [
    # código, descripción, fases, kVA mín, kVA máx, tipos, permite banco
    ("EST-TR1-P", "Transformador monofásico en poste (ejemplo)", 1, 5, 37.5, ["CONVENCIONAL", "AUTOPROTEGIDO"], False),
    ("EST-TR1-H", "Transformador monofásico en estructura H (ejemplo)", 1, 37.5, 167, ["CONVENCIONAL", "AUTOPROTEGIDO"], False),
    ("EST-BCO-3M", "Banco de tres monofásicos en estructura H (ejemplo)", 1, 10, 100, ["CONVENCIONAL"], True),
    ("EST-TR3-P", "Transformador trifásico en poste (ejemplo)", 3, 30, 75, ["CONVENCIONAL"], False),
    ("EST-TR3-H", "Transformador trifásico en plataforma H (ejemplo)", 3, 75, 300, ["CONVENCIONAL"], False),
    ("EST-TR3-PAD", "Transformador trifásico padmounted en base (ejemplo)", 3, 45, 500, ["PADMOUNTED"], False),
    ("EST-TR1-PAD", "Transformador monofásico padmounted (ejemplo)", 1, 25, 100, ["PADMOUNTED"], False),
    ("EST-SE-POT", "Transformador de potencia en subestación (ejemplo)", 3, 1000, 50000, ["POTENCIA"], False),
]
MATERIALES = [
    ("MAT-TRAFO", "Transformador de distribución (por serie)", "u", True),
    ("MAT-FUS-K6", "Tirafusible tipo K 6 A", "u", False), ("MAT-FUS-K10", "Tirafusible tipo K 10 A", "u", False),
    ("MAT-FUS-K15", "Tirafusible tipo K 15 A", "u", False), ("MAT-PARR-10", "Pararrayos 10 kV", "u", False),
    ("MAT-SECC-100", "Seccionador portafusible 100 A", "u", False),
    ("MAT-COND-2", "Conductor de aluminio 2 AWG", "m", False), ("MAT-COND-1/0", "Conductor de aluminio 1/0 AWG", "m", False),
    ("MAT-CONECT", "Conector de compresión", "u", False), ("MAT-VARILLA", "Varilla de puesta a tierra 1.8 m", "u", False),
    ("MAT-CABLE-T", "Cable de cobre desnudo 2 AWG para puesta a tierra", "m", False),
    ("MAT-CRUCETA", "Cruceta metálica", "u", False), ("MAT-AISL-PIN", "Aislador tipo pin", "u", False),
    ("MAT-MEDIDOR", "Medidor monofásico", "u", False), ("MAT-ACOMETIDA", "Cable de acometida", "m", False),
]
ACTIVIDADES = [
    ("INST-TRAFO", "Instalación de transformador", "DISTRIBUCION", "INSTALACION", False),
    ("RET-TRAFO", "Retiro de transformador", "DISTRIBUCION", "RETIRO", False),
    ("CAMB-TRAFO", "Cambio de transformador", "DISTRIBUCION", "CAMBIO", True),
    ("REPOS-FUS", "Reposición de fusible", "DISTRIBUCION", None, True),
    ("ATENC-EMER", "Atención de emergencia en red", "DISTRIBUCION", None, True),
    ("MANT-RED", "Mantenimiento de red de distribución", "DISTRIBUCION", None, False),
    ("PODA", "Poda de vegetación en la red", "DISTRIBUCION", None, False),
    ("MANIOBRA", "Maniobra en la red", "DISTRIBUCION", None, False),
    ("INSP-RED", "Inspección de red", "DISTRIBUCION", None, False),
    ("CORTE", "Corte de servicio", "COMERCIAL", None, False),
    ("RECONEX", "Reconexión de servicio", "COMERCIAL", None, False),
    ("CAMB-MED", "Cambio de medidor", "COMERCIAL", None, False),
    ("INSP-COM", "Inspección comercial", "COMERCIAL", None, False),
    ("TERMOGRAFIA", "Inspección termográfica", "TERMOGRAFIA", None, False),
    ("INSP-SEG", "Inspección de seguridad industrial", "SEGURIDAD", None, False),
]
NOMBRES_TIPO = {
    "CABLE_CAIDO": "Cable caído", "POSTE_CAIDO": "Poste caído", "CHISPORROTEO_INCENDIO": "Chisporroteo o incendio",
    "TRANSFORMADOR_DANADO": "Transformador dañado o explotado", "SIN_ENERGIA_SECTORIAL": "Sin energía (sectorial)",
    "SIN_ENERGIA_INDIVIDUAL": "Sin energía (individual)", "BAJO_VOLTAJE": "Bajo voltaje",
    "ALUMBRADO_PUBLICO": "Alumbrado público", "CONEXION_ILEGAL": "Conexión ilegal", "OTRO": "Otro",
}
# Feriados nacionales 2026 (verificar con el decreto de traslados vigente)
FERIADOS = [("2026-01-01", "Año Nuevo"), ("2026-02-16", "Carnaval"), ("2026-02-17", "Carnaval"),
            ("2026-04-03", "Viernes Santo"), ("2026-05-01", "Día del Trabajo"),
            ("2026-05-25", "Batalla de Pichincha (traslado)"), ("2026-08-10", "Primer Grito de Independencia"),
            ("2026-10-09", "Independencia de Guayaquil"), ("2026-11-02", "Día de los Difuntos"),
            ("2026-11-03", "Independencia de Cuenca"), ("2026-12-25", "Navidad")]


# Pérdidas máximas (W) por potencia: (kVA, vacío, con carga). VALORES REFERENCIALES para la clase de 13,8 kV:
# deben verificarse contra la edición vigente de NTE INEN 2114 y 2115 y corregirse con el importador de Excel.
PERDIDAS_INEN = {
    ("NTE INEN 2114", 1): [(3, 21, 70), (5, 31, 91), (10, 52, 142), (15, 68, 192), (25, 98, 289), (37.5, 130, 403),
                           (50, 160, 512), (75, 214, 713), (100, 263, 897), (167, 379, 1360)],
    ("NTE INEN 2115", 3): [(15, 80, 313), (30, 134, 514), (45, 182, 711), (50, 197, 776), (60, 225, 897),
                           (75, 266, 1075), (100, 330, 1369), (112.5, 361, 1516), (125, 390, 1662), (150, 447, 1951),
                           (200, 553, 2507), (225, 602, 2779), (250, 651, 3048), (300, 742, 3576), (350, 827, 4095),
                           (400, 908, 4607), (500, 1060, 5607), (630, 1243, 6865), (750, 1400, 7980),
                           (800, 1465, 8441), (1000, 1713, 10221)],
}
FUENTE_PERDIDAS = "Valor referencial cargado en la instalación: verificar con la edición vigente de la norma"


def sembrar_base(db: Session, catalogos_ejemplo: bool = True) -> None:
    """Datos que el sistema necesita para funcionar. Es idempotente: se ejecuta en cada arranque.

    catalogos_ejemplo=False (producción) no carga las estructuras ni los materiales de ejemplo: el catálogo
    homologado de CNEL EP se importa desde Excel."""
    # Permisos y roles
    perm = {p.codigo: p for p in db.scalars(select(Permiso))}
    for cod, desc in PERMISOS.items():
        if cod not in perm:
            perm[cod] = Permiso(codigo=cod, descripcion=desc)
            db.add(perm[cod])
    db.flush()
    for cod, cfg in ROLES.items():
        rol = db.scalar(select(Rol).where(Rol.codigo == cod))
        if rol is None:
            rol = Rol(codigo=cod, nombre=cfg["nombre"])
            db.add(rol)
            db.flush()
            for p in cfg["permisos"]:
                db.add(RolPermiso(rol_id=rol.id, permiso_id=perm[p].id))
    db.flush()
    for marca, cambios in ACTUALIZACIONES_ROLES.items():
        clave = f"actualizacion_roles:{marca}"
        if db.scalar(select(Secuencia).where(Secuencia.clave == clave)):
            continue
        for cod, permisos in cambios.items():
            rol = db.scalar(select(Rol).where(Rol.codigo == cod))
            for p in permisos if rol else []:
                if not db.scalar(select(RolPermiso).where(RolPermiso.rol_id == rol.id, RolPermiso.permiso_id == perm[p].id)):
                    db.add(RolPermiso(rol_id=rol.id, permiso_id=perm[p].id))
        db.add(Secuencia(clave=clave, valor=1))
    parametros.sembrar(db)
    if db.scalar(select(Usuario).where(Usuario.username == "sistema")) is None:
        db.add(Usuario(username="sistema", nombre="Procesos automáticos del sistema", activo=False))
    for cod, desc, fases, mn, mx, tipos, banco in ESTRUCTURAS if catalogos_ejemplo else []:
        if not db.scalar(select(CatalogoEstructura).where(CatalogoEstructura.codigo == cod)):
            db.add(CatalogoEstructura(codigo=cod, descripcion=desc, fases=fases, potencia_min_kva=mn,
                                      potencia_max_kva=mx, tipos_transformador=tipos, permite_banco=banco,
                                      vigente_desde=INICIO))
    for cod, desc, uni, es_t in MATERIALES if catalogos_ejemplo else []:
        if not db.scalar(select(CatalogoMaterial).where(CatalogoMaterial.codigo == cod)):
            db.add(CatalogoMaterial(codigo=cod, descripcion=desc, unidad=uni, es_transformador=es_t,
                                    vigente_desde=INICIO))
    for cod, desc, area, ev, emer in ACTIVIDADES:
        if not db.scalar(select(CatalogoActividad).where(CatalogoActividad.codigo == cod)):
            db.add(CatalogoActividad(codigo=cod, descripcion=desc, area=area, evento_transformador=ev,
                                     es_emergencia=emer, vigente_desde=INICIO))
    for (norma, fases), filas in PERDIDAS_INEN.items():
        for kva, vacio, carga in filas:
            cod = f"{norma.replace('NTE ', '').replace(' ', '')}-{kva:g}"
            if not db.scalar(select(CatalogoPerdidas).where(CatalogoPerdidas.codigo == cod)):
                db.add(CatalogoPerdidas(codigo=cod, norma=norma, fases=fases, potencia_kva=kva, perdidas_vacio_max_w=vacio,
                                        perdidas_carga_max_w=carga, fuente=FUENTE_PERDIDAS, vigente_desde=INICIO))
    for cod, nombre in NOMBRES_TIPO.items():
        if not db.scalar(select(TipoIncidente).where(TipoIncidente.codigo == cod)):
            p, palabras = TIPOS.get(cod, (4, {}))
            db.add(TipoIncidente(codigo=cod, nombre=nombre, prioridad_base=p, palabras_clave=list(palabras),
                                 vigente_desde=INICIO))
    # Curvas típicas iniciales (a recalcular con mediciones propias de la UN por temporada)
    if not db.scalar(select(CurvaTipo.id).limit(1)):
        for cat in CURVAS_BASE:
            for temp in ("SECA", "LLUVIOSA"):
                for td in ("LABORABLE", "FIN_SEMANA"):
                    for h, v in enumerate(curva(cat, temp, td)):
                        db.add(CurvaTipo(categoria=cat, temporada=temp, tipo_dia=td, hora=h, valor=v,
                                         fuente="Curva inicial de referencia (reemplazar con mediciones de la UN)"))
    for f, n in FERIADOS:
        d = date.fromisoformat(f)
        if db.get(Feriado, d) is None:
            db.add(Feriado(fecha=d, nombre=n))
    db.flush()


def asignar(db: Session, usuario: Usuario, roles: list[str], ambitos: list[tuple[str, int | None]]) -> None:
    for r in roles:
        rol = db.scalar(select(Rol).where(Rol.codigo == r))
        if not db.get(UsuarioRol, (usuario.id, rol.id)):
            db.add(UsuarioRol(usuario_id=usuario.id, rol_id=rol.id))
    for nivel, ref in ambitos:
        if not db.scalar(select(Ambito).where(Ambito.usuario_id == usuario.id, Ambito.nivel == nivel,
                                              Ambito.ref_id == ref)):
            db.add(Ambito(usuario_id=usuario.id, nivel=nivel, ref_id=ref))
    db.flush()


def crear_admin_inicial(db: Session, username: str) -> bool:
    """Primer administrador de producción (debe existir con el mismo nombre en Keycloak / Directorio Activo).

    Solo actúa si no hay ningún administrador activo, así que no sirve para escalar privilegios después."""
    from app.core import auditoria

    hay_admin = db.scalar(select(UsuarioRol.usuario_id).join(Rol, Rol.id == UsuarioRol.rol_id)
                          .join(Usuario, Usuario.id == UsuarioRol.usuario_id)
                          .where(Rol.codigo == "ADMIN", Usuario.activo.is_(True)).limit(1))
    if hay_admin:
        return False
    u = db.scalar(select(Usuario).where(Usuario.username == username))
    if u is None:
        u = Usuario(username=username, nombre=username, activo=True)
        db.add(u)
        db.flush()
    u.activo = True
    asignar(db, u, ["ADMIN"], [("UN", None)])
    auditoria.registrar(db, "ADMIN_INICIAL", entidad="usuario", entidad_id=u.id, detalle={"username": username})
    return True


if __name__ == "__main__":
    import logging
    import os
    import sys

    from app.db import SessionLocal

    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    with SessionLocal() as s:
        sembrar_base(s, catalogos_ejemplo="--catalogos-ejemplo" in sys.argv)
        admin = os.environ.get("GT_ADMIN_INICIAL", "").strip()
        if admin and crear_admin_inicial(s, admin):
            logging.info("Administrador inicial creado: %s", admin)
        s.commit()
