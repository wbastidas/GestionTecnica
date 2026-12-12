"""Módulo 1B — Sincronización con el SIG y alarmas de discrepancia.

El SIG es la fuente de la carga inicial; el sistema es la fuente de los movimientos de campo.
Cada verificación compara ambos y toda diferencia sin una OT que la explique se convierte en alarma.
El sistema NUNCA escribe en el SIG: las correcciones salen como solicitudes al Área SIG."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from pyproj import Transformer as Proj
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import connectors
from app.config import get_settings
from app.connectors.base import leer
from app.core import auditoria, parametros
from app.core.utilidades import ErrorNegocio, distancia_m, no_encontrado, notificar, prohibido, usuarios_con_rol
from app.db import ahora
from app.models import (
    OT,
    AlarmaHistorial,
    AlarmaSig,
    Alimentador,
    Cliente,
    ClienteTransformador,
    EstructuraSig,
    EventoTransformador,
    Poste,
    PuntoInstalacion,
    SigTransformador,
    SolicitudSig,
    Subestacion,
    SyncDiferencia,
    SyncEjecucion,
    Transformador,
    Usuario,
    Zona,
)

TIPOS = {
    "TRAFO_SIG_NO_EN_SISTEMA": ("MEDIA", "SISTEMA", "Transformador en SIG que no existe en el sistema"),
    "INSTALACION_NO_EN_SIG": ("MEDIA", "SIG", "Instalación registrada en el sistema que no aparece en el SIG"),
    "DATOS_DISTINTOS": ("ALTA", "AMBOS", "Serie o potencia distinta entre el sistema y el SIG"),
    "CAMBIO_SIG_SIN_OT": ("ALTA", "SISTEMA", "Cambio en el SIG sin OT ni evento en el sistema"),
    "UBICACION_DESPLAZADA": ("BAJA", "AMBOS", "Ubicación desplazada más de la distancia umbral"),
    "RETIRADO_ACTIVO_EN_SIG": ("ALTA", "SIG", "Transformador retirado o dado de baja que sigue activo en el SIG"),
    "CLIENTES_CAMBIADOS": ("MEDIA", "AMBOS", "Cambio en el número de clientes vinculados sin OT comercial"),
}
ESTADOS_ALARMA = ["ABIERTA", "EN_ANALISIS", "CORREGIDA_SISTEMA", "CORREGIDA_SIG", "JUSTIFICADA", "CERRADA"]
TRANSICIONES_ALARMA = {
    "ABIERTA": {"EN_ANALISIS", "CORREGIDA_SISTEMA", "CORREGIDA_SIG", "JUSTIFICADA"},
    "EN_ANALISIS": {"CORREGIDA_SISTEMA", "CORREGIDA_SIG", "JUSTIFICADA"},
    "CORREGIDA_SISTEMA": {"CERRADA", "EN_ANALISIS"},
    "CORREGIDA_SIG": {"CERRADA", "EN_ANALISIS"},
    "JUSTIFICADA": {"CERRADA", "EN_ANALISIS"},
}
ESTADOS_SIG_ACTIVOS = {"EN_SERVICIO", "ACTIVO", "ENERGIZADO", None, ""}
WKT_PUNTO = re.compile(r"POINT\s*Z?\s*\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)")


@lru_cache(maxsize=4)
def _proj(epsg: int) -> Proj:
    return Proj.from_crs(epsg, 4326, always_xy=True)


def wkt_a_latlon(wkt: str | None) -> tuple[float | None, float | None]:
    """Convierte la geometría del SIG (proyección configurable, típicamente UTM 17S) a WGS84."""
    if not wkt:
        return None, None
    m = WKT_PUNTO.search(wkt)
    if not m:
        return None, None
    x, y = float(m.group(1)), float(m.group(2))
    epsg = get_settings().sig_epsg_origen
    if epsg == 4326:
        return round(y, 7), round(x, 7)
    lon, lat = _proj(epsg).transform(x, y)
    return round(lat, 7), round(lon, 7)


def huella(reg, lat, lon, num_clientes) -> str:
    partes = [reg.serie, reg.potencia_kva, reg.fases, reg.poste_codigo_sig, reg.alimentador_codigo_sig,
              reg.estructura_codigo, None if lat is None else round(lat, 6), None if lon is None else round(lon, 6),
              reg.estado, num_clientes]
    return hashlib.sha256("|".join("" if p is None else str(p) for p in partes).encode()).hexdigest()


def _usuario_sistema(db: Session) -> int:
    return db.scalar(select(Usuario.id).where(Usuario.username == "sistema"))


# ---------------- Ejecución ----------------
def ejecutar(db: Session, tipo: str, usuario: Usuario | None = None) -> SyncEjecucion:
    if tipo == "DEMANDA":
        limite = parametros.obtener(db, "sig.limite_demanda_min")
        ultima = db.scalar(select(SyncEjecucion.inicio).where(SyncEjecucion.tipo == "DEMANDA")
                           .order_by(SyncEjecucion.id.desc()).limit(1))
        if ultima and ahora() - ultima < timedelta(minutes=limite):
            raise ErrorNegocio(f"Para no cargar el SIG, la consulta bajo demanda se permite cada {limite} minutos",
                               "limite_sig", 429)
    if tipo == "INICIAL" and db.scalar(select(SyncEjecucion.id).where(SyncEjecucion.tipo == "INICIAL",
                                                                       SyncEjecucion.estado == "OK")):
        raise ErrorNegocio("La carga inicial ya fue realizada y validada; use la verificación")
    ej = SyncEjecucion(tipo=tipo, usuario_id=usuario.id if usuario else None)
    db.add(ej)
    db.commit()
    try:
        _ejecutar(db, ej)
        ej.estado = "OK"
    except Exception as e:
        db.rollback()
        ej = db.get(SyncEjecucion, ej.id)
        ej.estado = "ERROR"
        ej.error = f"{type(e).__name__}: {e}"[:2000]
        if isinstance(e, ErrorNegocio):
            raise
    finally:
        ej.fin = ahora()
        auditoria.registrar(db, "SIG_SINCRONIZACION", usuario=usuario, entidad="sync_ejecucion", entidad_id=ej.id,
                            detalle={"tipo": tipo, "estado": ej.estado, "leidos": ej.leidos, "nuevos": ej.nuevos,
                                     "cambiados": ej.cambiados, "alarmas": ej.alarmas_creadas})
        db.commit()
    return ej


def _ejecutar(db: Session, ej: SyncEjecucion) -> None:
    con = connectors.sig(variante=0 if ej.tipo == "INICIAL" else 1)
    lectura = ahora()
    ses = leer("sig", "subestaciones", con.subestaciones)
    als = leer("sig", "alimentadores", con.alimentadores)
    pos = leer("sig", "postes", con.postes)
    ests = leer("sig", "estructuras", con.estructuras)
    trs = leer("sig", "transformadores", con.transformadores)
    clis = leer("sig", "clientes", con.clientes)
    ej.leidos = len(ses) + len(als) + len(pos) + len(ests) + len(trs) + len(clis)

    # --- Red ---
    zonas = {z.codigo: z for z in db.scalars(select(Zona))}
    se_db = {s.codigo_sig: s for s in db.scalars(select(Subestacion))}
    for r in ses:
        if r.zona_codigo not in zonas:
            zonas[r.zona_codigo] = Zona(codigo=r.zona_codigo, nombre=r.zona_codigo)
            db.add(zonas[r.zona_codigo])
            db.flush()
        lat, lon = wkt_a_latlon(r.geometria_wkt)
        s = se_db.get(r.codigo_sig) or Subestacion(codigo_sig=r.codigo_sig)
        s.nombre, s.zona_id, s.lat, s.lon, s.sig_ultima_lectura = r.nombre, zonas[r.zona_codigo].id, lat, lon, lectura
        if s.id is None:
            db.add(s)
        se_db[r.codigo_sig] = s
    db.flush()
    al_db = {a.codigo_sig: a for a in db.scalars(select(Alimentador))}
    for r in als:
        se = se_db[r.subestacion_codigo_sig]
        a = al_db.get(r.codigo_sig) or Alimentador(codigo_sig=r.codigo_sig)
        a.nombre, a.subestacion_id, a.zona_id, a.tension_kv, a.sig_ultima_lectura = (
            r.nombre, se.id, se.zona_id, r.tension_kv, lectura)
        if a.id is None:
            db.add(a)
        al_db[r.codigo_sig] = a
    db.flush()
    po_db = {p.codigo_sig: p for p in db.scalars(select(Poste))}
    for r in pos:
        lat, lon = wkt_a_latlon(r.geometria_wkt)
        p = po_db.get(r.codigo_sig) or Poste(codigo_sig=r.codigo_sig)
        al = al_db.get(r.alimentador_codigo_sig) if r.alimentador_codigo_sig else None
        p.codigo, p.alimentador_id, p.lat, p.lon = r.codigo, al.id if al else None, lat, lon
        p.direccion, p.sector, p.ciudad, p.sig_ultima_lectura = r.direccion, r.sector, r.ciudad, lectura
        if p.id is None:
            db.add(p)
        po_db[r.codigo_sig] = p
    db.flush()
    es_db = {e.codigo_sig: e for e in db.scalars(select(EstructuraSig))}
    for r in ests:
        p = po_db.get(r.poste_codigo_sig)
        if not p:
            continue
        e = es_db.get(r.codigo_sig) or EstructuraSig(codigo_sig=r.codigo_sig)
        e.poste_id, e.codigo_estructura, e.sig_ultima_lectura = p.id, r.codigo_estructura, lectura
        if e.id is None:
            db.add(e)
    cl_db = {c.codigo_unico: c for c in db.scalars(select(Cliente))}
    ct_db = {c.cliente_id: c for c in db.scalars(select(ClienteTransformador))}
    conteo_clientes: dict[str, int] = {}
    for r in clis:
        lat, lon = wkt_a_latlon(r.geometria_wkt)
        c = cl_db.get(r.codigo_unico) or Cliente(codigo_unico=r.codigo_unico)
        c.nombre, c.categoria, c.cedula, c.telefono = r.nombre, r.categoria, r.cedula, r.telefono
        c.direccion, c.sector, c.ciudad, c.lat, c.lon = r.direccion, r.sector, r.ciudad, lat, lon
        c.sensible, c.tipo_sensible, c.sig_ultima_lectura = r.sensible, r.tipo_sensible, lectura
        if c.id is None:
            db.add(c)
            db.flush()
        if r.transformador_codigo_sig:
            conteo_clientes[r.transformador_codigo_sig] = conteo_clientes.get(r.transformador_codigo_sig, 0) + 1
            v = ct_db.get(c.id) or ClienteTransformador(cliente_id=c.id)
            v.transformador_codigo_sig, v.sig_ultima_lectura = r.transformador_codigo_sig, lectura
            if v.id is None:
                db.add(v)
    db.flush()

    # --- Transformadores (copia cruda con huella) ---
    st_db = {s.codigo_sig: s for s in db.scalars(select(SigTransformador))}
    cambiados: list[tuple[SigTransformador, Any]] = []
    vistos: set[str] = set()
    for r in trs:
        lat, lon = wkt_a_latlon(r.geometria_wkt)
        n_cli = int(r.datos.get("num_clientes", conteo_clientes.get(r.codigo_sig, 0)))
        h = huella(r, lat, lon, n_cli)
        vistos.add(r.codigo_sig)
        s = st_db.get(r.codigo_sig)
        if s is None:
            s = SigTransformador(codigo_sig=r.codigo_sig, huella=h)
            db.add(s)
            ej.nuevos += 1
            if ej.tipo != "INICIAL":
                cambiados.append((s, r, True))
        elif s.huella != h or not s.vigente:
            antes = (s.serie, float(s.potencia_kva or 0), s.fases, s.poste_codigo_sig, s.alimentador_codigo_sig,
                     s.estructura_codigo, round(float(s.lat or 0), 6), round(float(s.lon or 0), 6), s.estado_sig)
            despues = (r.serie, float(r.potencia_kva or 0), r.fases, r.poste_codigo_sig, r.alimentador_codigo_sig,
                       r.estructura_codigo, round(lat or 0, 6), round(lon or 0, 6), r.estado)
            s.huella_anterior, s.huella, s.cambiado_en = s.huella, h, lectura
            s.num_clientes_anterior = s.num_clientes
            ej.cambiados += 1
            cambiados.append((s, r, antes != despues or not s.vigente))
        s.serie, s.potencia_kva, s.fases = r.serie, r.potencia_kva, r.fases
        s.poste_codigo_sig, s.alimentador_codigo_sig, s.estructura_codigo = (
            r.poste_codigo_sig, r.alimentador_codigo_sig, r.estructura_codigo)
        s.lat, s.lon, s.estado_sig, s.num_clientes = lat, lon, r.estado, n_cli
        s.fecha_edicion_sig, s.datos, s.vigente, s.sig_ultima_lectura = r.fecha_edicion, r.datos, True, lectura
    if not con.soporta_incremental() or ej.tipo == "INICIAL":
        for cod, s in st_db.items():
            if cod not in vistos and s.vigente:
                s.vigente = False
                s.cambiado_en = lectura
                ej.desaparecidos += 1
    db.flush()

    if ej.tipo == "INICIAL":
        _carga_inicial(db, ej, po_db, al_db)
    else:
        _comparar(db, ej, cambiados, lectura)
    ej.resumen = {"subestaciones": len(ses), "alimentadores": len(als), "postes": len(pos),
                  "estructuras": len(ests), "transformadores": len(trs), "clientes": len(clis)}


def _carga_inicial(db: Session, ej: SyncEjecucion, po_db, al_db) -> None:
    sistema = _usuario_sistema(db)
    existentes = {t.serie for t in db.scalars(select(Transformador))}
    for s in db.scalars(select(SigTransformador).where(SigTransformador.vigente.is_(True))):
        if not s.serie or s.serie in existentes:
            continue
        poste = po_db.get(s.poste_codigo_sig)
        if poste is None:
            continue
        al = al_db.get(s.alimentador_codigo_sig)
        se = db.get(Subestacion, al.subestacion_id) if al else None
        punto = PuntoInstalacion(codigo=f"PI-{poste.codigo}", codigo_sig=s.codigo_sig, poste_id=poste.id,
                                 alimentador_id=al.id if al else None, subestacion_id=se.id if se else None,
                                 zona_id=al.zona_id if al else None, estructura_codigo=s.estructura_codigo,
                                 lat=s.lat or poste.lat, lon=s.lon or poste.lon)
        db.add(punto)
        db.flush()
        d = s.datos or {}
        t = Transformador(serie=s.serie, codigo_sig=s.codigo_sig, potencia_kva=s.potencia_kva or 0,
                          fases=s.fases or 1, tipo=d.get("tipo") or "CONVENCIONAL", fabricante=d.get("fabricante"),
                          anio_fabricacion=d.get("anio_fabricacion"), perdidas_vacio_w=d.get("perdidas_vacio_w"),
                          perdidas_carga_w=d.get("perdidas_carga_w"), tiene_medicion=d.get("tiene_medicion"),
                          estado="INSTALADO", punto_instalacion_id=punto.id)
        db.add(t)
        db.flush()
        db.add(EventoTransformador(
            transformador_id=t.id, tipo="CARGA_INICIAL_SIG", fecha=ahora(), estado_anterior=None,
            estado_nuevo="INSTALADO", punto_instalacion_id=punto.id, poste_id=poste.id,
            estructura_codigo=s.estructura_codigo, alimentador_id=punto.alimentador_id,
            subestacion_id=punto.subestacion_id, zona_id=punto.zona_id, lat=punto.lat, lon=punto.lon,
            registrado_por=sistema, datos={"sync_ejecucion_id": ej.id}))
        existentes.add(s.serie)


def _hay_explicacion(db: Session, t: Transformador | None, s: SigTransformador, ventana: timedelta,
                     area: str | None = None) -> bool:
    ref = s.fecha_edicion_sig or s.cambiado_en or ahora()
    desde, hasta = ref - ventana, ref + ventana
    if t is not None:
        if db.scalar(select(EventoTransformador.id).where(
                EventoTransformador.transformador_id == t.id, EventoTransformador.fecha.between(desde, hasta),
                EventoTransformador.tipo.notin_(["MEDICION", "INSPECCION", "CARGA_INICIAL_SIG"])).limit(1)):
            return True
    poste = db.scalar(select(Poste).where(Poste.codigo_sig == s.poste_codigo_sig)) if s.poste_codigo_sig else None
    if poste is not None:
        q = select(OT.id).where(OT.poste_codigo == poste.codigo, OT.fecha_asignacion.between(desde, hasta))
        if area:
            q = q.where(OT.area == area)
        if db.scalar(q.limit(1)):
            return True
    return False


def _comparar(db: Session, ej: SyncEjecucion, cambiados, lectura: datetime) -> None:
    umbral = float(parametros.obtener(db, "sig.distancia_umbral_m"))
    ventana = timedelta(hours=parametros.obtener(db, "sig.ventana_ot_horas"))
    trafos = list(db.scalars(select(Transformador)))
    por_codigo = {t.codigo_sig: t for t in trafos if t.codigo_sig}
    por_serie = {t.serie: t for t in trafos}
    sigs = list(db.scalars(select(SigTransformador).where(SigTransformador.vigente.is_(True))))
    claves_vigentes: set[str] = set()
    emparejados: set[int] = set()

    def alarma(tipo, s: SigTransformador | None, t: Transformador | None, descripcion: str, detalle: dict):
        clave = f"{tipo}:{(s.codigo_sig if s else None) or (t.serie if t else '')}"
        claves_vigentes.add(clave)
        crear_alarma(db, ej, tipo, clave, descripcion, detalle, s, t)

    for s in sigs:
        t = por_codigo.get(s.codigo_sig) or (por_serie.get(s.serie) if s.serie else None)
        if t is None:
            alarma("TRAFO_SIG_NO_EN_SISTEMA", s, None,
                   f"El SIG tiene el transformador {s.codigo_sig} (serie {s.serie or 's/n'}, "
                   f"{float(s.potencia_kva or 0):g} kVA) que no existe en el sistema.",
                   {"serie_sig": s.serie, "potencia_sig": float(s.potencia_kva or 0)})
            continue
        emparejados.add(t.id)
        if not t.codigo_sig:
            t.codigo_sig = s.codigo_sig
        activo_sig = (s.estado_sig or "").upper() in ESTADOS_SIG_ACTIVOS
        if t.estado != "INSTALADO" and activo_sig:
            alarma("RETIRADO_ACTIVO_EN_SIG", s, t,
                   f"El transformador {t.serie} está {t.estado} en el sistema pero sigue activo en el SIG "
                   f"({s.codigo_sig}).", {"estado_sistema": t.estado})
            continue
        if (s.serie and s.serie != t.serie) or (s.potencia_kva and float(s.potencia_kva) != float(t.potencia_kva)):
            alarma("DATOS_DISTINTOS", s, t,
                   f"{s.codigo_sig}: sistema serie {t.serie} / {float(t.potencia_kva):g} kVA; SIG serie "
                   f"{s.serie} / {float(s.potencia_kva or 0):g} kVA.",
                   {"serie": [t.serie, s.serie], "potencia_kva": [float(t.potencia_kva), float(s.potencia_kva or 0)]})
        if t.estado == "INSTALADO" and t.punto_instalacion_id and s.lat is not None:
            p = db.get(PuntoInstalacion, t.punto_instalacion_id)
            d = distancia_m(p.lat, p.lon, s.lat, s.lon)
            if d > umbral:
                alarma("UBICACION_DESPLAZADA", s, t,
                       f"{t.serie}: la ubicación del SIG está a {d:.0f} m del punto registrado en el sistema "
                       f"(umbral {umbral:g} m).", {"distancia_m": round(d, 1),
                                                    "sistema": [float(p.lat), float(p.lon)],
                                                    "sig": [float(s.lat), float(s.lon)]})

    for s, r, cambio_atributos in cambiados:
        t = por_codigo.get(s.codigo_sig) or (por_serie.get(s.serie) if s.serie else None)
        if s.num_clientes_anterior is not None and s.num_clientes != s.num_clientes_anterior:
            if not _hay_explicacion(db, None, s, ventana, area="COMERCIAL"):
                alarma("CLIENTES_CAMBIADOS", s, t,
                       f"{s.codigo_sig}: los clientes vinculados pasaron de {s.num_clientes_anterior} a "
                       f"{s.num_clientes} sin OT comercial.",
                       {"antes": s.num_clientes_anterior, "despues": s.num_clientes})
        if t is not None and cambio_atributos and not _hay_explicacion(db, t, s, ventana):
            alarma("CAMBIO_SIG_SIN_OT", s, t,
                   f"El registro {s.codigo_sig} ({t.serie}) cambió en el SIG el "
                   f"{(s.fecha_edicion_sig or lectura):%Y-%m-%d} sin OT ni evento en el sistema que lo explique.",
                   {"fecha_edicion_sig": (s.fecha_edicion_sig or lectura).isoformat(),
                    "estructura_sig": s.estructura_codigo})

    for t in trafos:
        if t.estado == "INSTALADO" and t.id not in emparejados:
            alarma("INSTALACION_NO_EN_SIG", None, t,
                   f"El transformador {t.serie} ({float(t.potencia_kva):g} kVA) está instalado según el sistema "
                   "pero no aparece en el SIG.", {"punto_instalacion_id": t.punto_instalacion_id})

    # Alarmas cuya diferencia ya no aparece: se marcan como corregidas (el cierre sigue siendo manual)
    for a in db.scalars(select(AlarmaSig).where(AlarmaSig.estado.in_(["ABIERTA", "EN_ANALISIS"]))):
        if a.clave not in claves_vigentes:
            nuevo = "CORREGIDA_SIG" if a.lado in ("SIG", "AMBOS") else "CORREGIDA_SISTEMA"
            db.add(AlarmaHistorial(alarma_id=a.id, estado_anterior=a.estado, estado_nuevo=nuevo,
                                   comentario=f"Verificación #{ej.id}: la diferencia ya no aparece"))
            a.estado = nuevo


def crear_alarma(db: Session, ej: SyncEjecucion, tipo: str, clave: str, descripcion: str, detalle: dict,
                 s: SigTransformador | None, t: Transformador | None) -> AlarmaSig | None:
    sev, lado, _ = TIPOS[tipo]
    dif = SyncDiferencia(ejecucion_id=ej.id, tipo=tipo, codigo_sig=s.codigo_sig if s else None,
                         transformador_id=t.id if t else None, detalle=detalle)
    db.add(dif)
    existente = db.scalar(select(AlarmaSig).where(AlarmaSig.clave == clave, AlarmaSig.estado != "CERRADA"))
    if existente:
        dif.alarma_id = existente.id
        return None
    zona = alim = None
    if t and t.punto_instalacion_id:
        p = db.get(PuntoInstalacion, t.punto_instalacion_id)
        zona, alim = p.zona_id, p.alimentador_id
    elif s and s.alimentador_codigo_sig:
        al = db.scalar(select(Alimentador).where(Alimentador.codigo_sig == s.alimentador_codigo_sig))
        if al:
            zona, alim = al.zona_id, al.id
    if lado == "SIG":
        resp = (usuarios_con_rol(db, "ANALISTA_SIG") or [None])[0]
    else:
        resp = (usuarios_con_rol(db, "JEFE", zona) or usuarios_con_rol(db, "ANALISTA_SIG") or [None])[0]
    plazo_h = parametros.obtener(db, "sig.plazo_alarma_horas")[sev]
    a = AlarmaSig(tipo=tipo, severidad=sev, lado=lado, clave=clave, descripcion=descripcion, detalle=detalle,
                  transformador_id=t.id if t else None, codigo_sig=s.codigo_sig if s else None, zona_id=zona,
                  alimentador_id=alim, responsable_id=resp, plazo=ahora() + timedelta(hours=plazo_h),
                  ejecucion_id=ej.id)
    db.add(a)
    db.flush()
    dif.alarma_id = a.id
    db.add(AlarmaHistorial(alarma_id=a.id, estado_anterior=None, estado_nuevo="ABIERTA",
                           comentario=f"Creada por la verificación #{ej.id}"))
    ej.alarmas_creadas += 1
    if lado in ("SIG", "AMBOS"):
        accion = {"INSTALACION_NO_EN_SIG": "CREAR", "RETIRADO_ACTIVO_EN_SIG": "DAR_DE_BAJA",
                  "UBICACION_DESPLAZADA": "REUBICAR"}.get(tipo, "ACTUALIZAR")
        propuestos: dict[str, Any] = {}
        if t is not None:
            propuestos = {"serie": t.serie, "potencia_kva": float(t.potencia_kva), "estado": t.estado}
            if t.punto_instalacion_id:
                p = db.get(PuntoInstalacion, t.punto_instalacion_id)
                propuestos.update(lat=float(p.lat), lon=float(p.lon), estructura=p.estructura_codigo)
        db.add(SolicitudSig(alarma_id=a.id, codigo_sig=a.codigo_sig, transformador_id=a.transformador_id,
                            accion=accion, descripcion=descripcion, datos_propuestos=propuestos))
    notificar(db, [resp] + (usuarios_con_rol(db, "ANALISTA_SIG") if lado != "SISTEMA" else []),
              f"Alarma SIG {sev.lower()}: {TIPOS[tipo][2]}", descripcion, f"/sig/alarmas/{a.id}",
              "ERROR" if sev == "ALTA" else "ADVERTENCIA")
    return a


# ---------------- Flujo de la alarma ----------------
def cambiar_estado_alarma(db: Session, ctx, alarma_id: int, estado: str, comentario: str | None,
                          evidencia_archivo_id: int | None = None) -> AlarmaSig:
    a = db.get(AlarmaSig, alarma_id)
    if a is None:
        raise no_encontrado("Alarma")
    if a.zona_id or a.alimentador_id:
        if not ctx.tiene("sig.solicitudes"):  # el analista SIG ve todas
            ctx.exige_ambito(zona_id=a.zona_id, alimentador_id=a.alimentador_id)
    if estado not in TRANSICIONES_ALARMA.get(a.estado, set()):
        raise ErrorNegocio(f"No se puede pasar la alarma de {a.estado} a {estado}", "transicion_invalida")
    if estado == "CERRADA":
        ctx.exige("sig.cerrar")
        if not (comentario or a.evidencia_cierre) or len((comentario or a.evidencia_cierre or "")) < 10:
            raise ErrorNegocio("El cierre exige evidencia (descripción de la corrección o justificación)")
        ultimo = db.scalar(select(AlarmaHistorial).where(AlarmaHistorial.alarma_id == a.id)
                           .order_by(AlarmaHistorial.id.desc()).limit(1))
        if ultimo and ultimo.usuario_id == ctx.usuario.id:
            raise prohibido("Segregación de funciones: quien corrigió o justificó no puede cerrar la alarma")
        a.cerrada_en, a.cerrada_por, a.resolucion = ahora(), ctx.usuario.id, a.estado
    else:
        ctx.exige("sig.gestionar")
        if estado in ("CORREGIDA_SISTEMA", "CORREGIDA_SIG", "JUSTIFICADA"):
            if not comentario or len(comentario) < 10:
                raise ErrorNegocio("Describa la corrección o la justificación (mínimo 10 caracteres)")
            a.evidencia_cierre = comentario
            if evidencia_archivo_id:
                a.evidencia_archivo_id = evidencia_archivo_id
    db.add(AlarmaHistorial(alarma_id=a.id, estado_anterior=a.estado, estado_nuevo=estado, usuario_id=ctx.usuario.id,
                           comentario=comentario))
    auditoria.registrar(db, "SIG_ALARMA_ESTADO", usuario=ctx.usuario, entidad="alarma_sig", entidad_id=a.id,
                        detalle={"de": a.estado, "a": estado}, ip=ctx.ip)
    a.estado = estado
    if a.responsable_id is None:
        a.responsable_id = ctx.usuario.id
    return a


def escalar_vencidas(db: Session) -> int:
    """Alarmas vencidas escalan al jefe inmediato y luego al director."""
    horas = parametros.obtener(db, "sig.escalamiento_horas")
    n = 0
    for a in db.scalars(select(AlarmaSig).where(AlarmaSig.estado != "CERRADA", AlarmaSig.plazo < ahora())):
        limite = a.plazo + timedelta(hours=horas * a.nivel_escalamiento)
        if a.nivel_escalamiento >= 2 or ahora() < limite:
            continue
        a.nivel_escalamiento += 1
        if a.nivel_escalamiento == 1:
            resp = db.get(Usuario, a.responsable_id) if a.responsable_id else None
            destino = [resp.jefe_id] if resp and resp.jefe_id else usuarios_con_rol(db, "JEFE", a.zona_id)
        else:
            destino = usuarios_con_rol(db, "DIRECTOR")
        notificar(db, destino, f"Alarma SIG vencida (escalamiento nivel {a.nivel_escalamiento})", a.descripcion,
                  f"/sig/alarmas/{a.id}", "ERROR")
        db.add(AlarmaHistorial(alarma_id=a.id, estado_anterior=a.estado, estado_nuevo=a.estado,
                               comentario=f"Escalada al nivel {a.nivel_escalamiento} por vencimiento"))
        n += 1
    db.commit()
    return n
