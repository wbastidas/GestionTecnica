"""Administración: usuarios/roles/ámbitos, parámetros con doble aprobación, catálogos, conectores y auditoría."""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.red import CATALOGOS
from app.api.util import fila, paginar
from app.config import get_settings
from app.core import auditoria, parametros
from app.core.utilidades import ErrorNegocio, no_encontrado, notificar, prohibido, usuarios_con_rol
from app.db import ahora, get_db
from app.models import (
    Ambito,
    Auditoria,
    CambioConfiguracion,
    ConectorEjecucion,
    Parametro,
    Permiso,
    Rol,
    RolPermiso,
    Usuario,
    UsuarioRol,
)
from app.security.deps import Contexto, requiere

router = APIRouter(prefix="/admin", tags=["Administración"])
NIVELES = {"UN", "ZONA", "SUBESTACION", "ALIMENTADOR"}


# ---------------- Usuarios, roles y ámbitos ----------------
def _usuario(db: Session, u: Usuario) -> dict:
    d = fila(u, excluir={"oidc_sub"})
    d["email"] = u.email
    d["roles"] = [ur.rol.codigo for ur in u.roles]
    d["ambitos"] = [{"nivel": a.nivel, "ref_id": a.ref_id} for a in u.ambitos]
    d["jefe"] = db.get(Usuario, u.jefe_id).nombre if u.jefe_id else None
    return d


@router.get("/usuarios")
def usuarios(q: str | None = None, rol: str | None = None, pagina: int = 1,
             ctx: Contexto = Depends(requiere("admin.usuarios", "auditoria.ver")), db: Session = Depends(get_db)):
    consulta = select(Usuario).where(Usuario.username != "sistema")
    if q:
        consulta = consulta.where((Usuario.username.like(f"%{q}%")) | (Usuario.nombre.like(f"%{q}%")))
    if rol:
        consulta = consulta.join(UsuarioRol, UsuarioRol.usuario_id == Usuario.id).join(Rol).where(Rol.codigo == rol)
    return paginar(db, consulta.order_by(Usuario.nombre), pagina, 100, lambda u: _usuario(db, u))


class AmbitoIn(BaseModel):
    nivel: str
    ref_id: int | None = None


class UsuarioIn(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9._-]{3,80}$")
    nombre: str = Field(min_length=3, max_length=160)
    email: str | None = Field(default=None, max_length=160)
    roles: list[str] = Field(min_length=1)
    ambitos: list[AmbitoIn] = Field(min_length=1)
    persona_id: int | None = None
    jefe_id: int | None = None
    activo: bool = True


def _aplicar(db: Session, u: Usuario, datos: UsuarioIn) -> None:
    roles = {r.codigo: r for r in db.scalars(select(Rol).where(Rol.codigo.in_(datos.roles)))}
    faltan = set(datos.roles) - set(roles)
    if faltan:
        raise ErrorNegocio(f"Roles inexistentes: {', '.join(sorted(faltan))}")
    for a in datos.ambitos:
        if a.nivel not in NIVELES or (a.nivel != "UN" and a.ref_id is None):
            raise ErrorNegocio("Ámbito inválido")
    if datos.jefe_id and datos.jefe_id == u.id:
        raise ErrorNegocio("Un usuario no puede ser su propio jefe")
    u.nombre, u.email, u.persona_id, u.jefe_id, u.activo = (datos.nombre, datos.email, datos.persona_id,
                                                            datos.jefe_id, datos.activo)
    u.roles.clear()
    u.ambitos.clear()
    db.flush()
    for r in roles.values():
        u.roles.append(UsuarioRol(rol_id=r.id))
    for a in {(a.nivel, a.ref_id if a.nivel != "UN" else None) for a in datos.ambitos}:
        u.ambitos.append(Ambito(nivel=a[0], ref_id=a[1]))


@router.post("/usuarios", summary="Alta de usuario (la identidad y el 2FA viven en Keycloak)")
def crear_usuario(datos: UsuarioIn, ctx: Contexto = Depends(requiere("admin.usuarios")), db: Session = Depends(get_db)):
    if db.scalar(select(Usuario).where(Usuario.username == datos.username)):
        raise ErrorNegocio("El usuario ya existe")
    u = Usuario(username=datos.username, nombre=datos.nombre)
    db.add(u)
    db.flush()
    _aplicar(db, u, datos)
    auditoria.registrar(db, "USUARIO_CREAR", usuario=ctx.usuario, entidad="usuario", entidad_id=u.id,
                        detalle={"roles": datos.roles, "ambitos": [a.model_dump() for a in datos.ambitos]}, ip=ctx.ip)
    db.commit()
    return _usuario(db, u)


@router.put("/usuarios/{usuario_id}")
def editar_usuario(usuario_id: int, datos: UsuarioIn, ctx: Contexto = Depends(requiere("admin.usuarios")),
                   db: Session = Depends(get_db)):
    u = db.get(Usuario, usuario_id)
    if u is None or u.username == "sistema":
        raise no_encontrado("Usuario")
    if u.id == ctx.usuario.id:
        raise prohibido("Segregación de funciones: no puede modificar sus propios roles ni ámbitos")
    antes = _usuario(db, u)
    _aplicar(db, u, datos)
    auditoria.registrar(db, "USUARIO_EDITAR", usuario=ctx.usuario, entidad="usuario", entidad_id=u.id,
                        detalle={"antes": {k: antes[k] for k in ("roles", "ambitos", "activo")},
                                 "despues": {"roles": datos.roles, "ambitos": [a.model_dump() for a in datos.ambitos],
                                             "activo": datos.activo}}, ip=ctx.ip)
    db.commit()
    return _usuario(db, u)


@router.get("/roles")
def roles(ctx: Contexto = Depends(requiere("admin.usuarios", "auditoria.ver")), db: Session = Depends(get_db)):
    res = []
    for r in db.scalars(select(Rol).order_by(Rol.codigo)):
        perms = list(db.scalars(select(Permiso.codigo).join(RolPermiso, RolPermiso.permiso_id == Permiso.id)
                                .where(RolPermiso.rol_id == r.id).order_by(Permiso.codigo)))
        res.append({**fila(r), "permisos": perms})
    return {"roles": res, "permisos": [fila(p) for p in db.scalars(select(Permiso).order_by(Permiso.codigo))]}


# ---------------- Parámetros (doble aprobación) ----------------
@router.get("/parametros")
def lista_parametros(modulo: str | None = None, ctx: Contexto = Depends(requiere("admin.parametros", "auditoria.ver")),
                     db: Session = Depends(get_db)):
    q = select(Parametro).order_by(Parametro.modulo, Parametro.clave)
    if modulo:
        q = q.where(Parametro.modulo == modulo)
    pendientes = {c.clave for c in db.scalars(select(CambioConfiguracion).where(CambioConfiguracion.estado == "PENDIENTE"))}
    return [{**fila(p), "cambio_pendiente": p.clave in pendientes} for p in db.scalars(q)]


class PropuestaIn(BaseModel):
    clave: str
    valor: Any
    motivo: str = Field(min_length=5, max_length=400)


@router.post("/parametros/cambios", summary="Proponer un cambio (lo aprueba otro administrador)")
def proponer(datos: PropuestaIn, ctx: Contexto = Depends(requiere("admin.parametros")), db: Session = Depends(get_db)):
    p = db.get(Parametro, datos.clave)
    if p is None:
        raise no_encontrado("Parámetro")
    if type(datos.valor) is not type(p.valor) and not (isinstance(p.valor, (int, float))
                                                       and isinstance(datos.valor, (int, float))):
        raise ErrorNegocio("El nuevo valor no tiene el mismo tipo que el actual")
    if db.scalar(select(CambioConfiguracion).where(CambioConfiguracion.clave == p.clave,
                                                   CambioConfiguracion.estado == "PENDIENTE")):
        raise ErrorNegocio("Ya existe un cambio pendiente para este parámetro")
    c = CambioConfiguracion(clave=p.clave, valor_anterior=p.valor, valor_nuevo=datos.valor, motivo=datos.motivo,
                            solicitado_por=ctx.usuario.id)
    db.add(c)
    db.flush()
    notificar(db, [u for u in usuarios_con_rol(db, "ADMIN") if u != ctx.usuario.id], "Cambio de parámetro por aprobar",
              f"{p.clave}: {datos.motivo}", "/admin/parametros", "ADVERTENCIA")
    auditoria.registrar(db, "PARAMETRO_PROPONER", usuario=ctx.usuario, entidad="cambio_configuracion", entidad_id=c.id,
                        detalle={"clave": p.clave, "de": p.valor, "a": datos.valor}, ip=ctx.ip)
    db.commit()
    return fila(c)


@router.get("/parametros/cambios")
def cambios(estado: str | None = "PENDIENTE", ctx: Contexto = Depends(requiere("admin.parametros", "auditoria.ver")),
            db: Session = Depends(get_db)):
    q = select(CambioConfiguracion).order_by(CambioConfiguracion.id.desc()).limit(200)
    if estado:
        q = q.where(CambioConfiguracion.estado == estado)
    res = []
    for c in db.scalars(q):
        d = fila(c)
        d["solicitado_por_nombre"] = db.get(Usuario, c.solicitado_por).nombre
        res.append(d)
    return res


class DecisionCambio(BaseModel):
    decision: str = Field(pattern="^(APROBADO|RECHAZADO)$")


@router.post("/parametros/cambios/{cambio_id}/decision")
def decidir_cambio(cambio_id: int, datos: DecisionCambio, ctx: Contexto = Depends(requiere("admin.parametros")),
                   db: Session = Depends(get_db)):
    c = db.get(CambioConfiguracion, cambio_id, with_for_update=True)
    if c is None:
        raise no_encontrado("Cambio")
    if c.estado != "PENDIENTE":
        raise ErrorNegocio("El cambio ya fue resuelto")
    if c.solicitado_por == ctx.usuario.id:
        raise prohibido("Doble aprobación: otro administrador debe aprobar el cambio")
    c.estado, c.resuelto_por, c.resuelto_en = datos.decision, ctx.usuario.id, ahora()
    if datos.decision == "APROBADO":
        p = db.get(Parametro, c.clave)
        p.valor, p.actualizado_en = c.valor_nuevo, ahora()
    auditoria.registrar(db, "PARAMETRO_" + datos.decision, usuario=ctx.usuario, entidad="cambio_configuracion",
                        entidad_id=c.id, detalle={"clave": c.clave, "valor": c.valor_nuevo}, ip=ctx.ip)
    notificar(db, [c.solicitado_por], f"Cambio de parámetro {datos.decision.lower()}", c.clave, "/admin/parametros")
    db.commit()
    return fila(c)


# ---------------- Catálogos ----------------
def _convertir(col, valor):
    if valor is None or valor == "":
        return None
    tipo = col.type.python_type if hasattr(col.type, "python_type") else str
    if col.key == "tipos_transformador" or col.key == "palabras_clave":
        return [x.strip() for x in str(valor).split(",") if x.strip()]
    try:
        if tipo is bool:
            return str(valor).strip().upper() in ("1", "SI", "SÍ", "TRUE", "VERDADERO", "X")
        if tipo is date:
            return valor.date() if isinstance(valor, datetime) else date.fromisoformat(str(valor)[:10])
        if tipo in (int, float):
            return tipo(valor)
    except (NotImplementedError, ValueError):
        pass
    return str(valor).strip()


@router.post("/catalogos/{tipo}/importar", summary="Importar un catálogo desde Excel (fila 1 = nombres de columna)")
async def importar_catalogo(tipo: str, archivo: UploadFile = File(...), cerrar_ausentes: bool = False,
                            ctx: Contexto = Depends(requiere("admin.catalogos")), db: Session = Depends(get_db)):
    from openpyxl import load_workbook

    modelo = CATALOGOS.get(tipo)
    if modelo is None:
        raise no_encontrado("Catálogo")
    contenido = await archivo.read(5 * 1024 * 1024 + 1)
    if len(contenido) > 5 * 1024 * 1024 or not contenido.startswith(b"PK"):
        raise ErrorNegocio("Suba un archivo .xlsx de máximo 5 MB")
    hoja = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True).active
    filas = hoja.iter_rows(values_only=True)
    encabezado = [str(c).strip().lower() if c else "" for c in next(filas, [])]
    columnas = {c.key: c for c in modelo.__table__.columns if c.key != "id"}
    if "codigo" not in encabezado:
        raise ErrorNegocio("La hoja debe tener la columna 'codigo'")
    desconocidas = [c for c in encabezado if c and c not in columnas]
    if desconocidas:
        raise ErrorNegocio(f"Columnas desconocidas: {', '.join(desconocidas)}")
    creados = actualizados = 0
    vistos = set()
    errores = []
    for n, valores in enumerate(filas, start=2):
        if not valores or all(v in (None, "") for v in valores):
            continue
        datos = {k: _convertir(columnas[k], v) for k, v in zip(encabezado, valores, strict=False) if k}
        cod = datos.get("codigo")
        if not cod:
            errores.append(f"Fila {n}: sin código")
            continue
        vistos.add(cod)
        datos.setdefault("vigente_desde", date.today())
        obj = db.scalar(select(modelo).where(modelo.codigo == cod))
        if obj is None:
            faltan = [k for k, c in columnas.items() if not c.nullable and c.default is None and k not in datos]
            if faltan:
                errores.append(f"Fila {n}: faltan {', '.join(faltan)}")
                continue
            db.add(modelo(**datos))
            creados += 1
        else:
            for k, v in datos.items():
                setattr(obj, k, v)
            actualizados += 1
    cerrados = 0
    if cerrar_ausentes:
        for obj in db.scalars(select(modelo).where(modelo.vigente_hasta.is_(None))):
            if obj.codigo not in vistos:
                obj.vigente_hasta = date.today() - timedelta(days=1)
                cerrados += 1
    if errores:
        db.rollback()
        raise ErrorNegocio("No se importó nada. " + "; ".join(errores[:20]))
    auditoria.registrar(db, "CATALOGO_IMPORTAR", usuario=ctx.usuario, entidad=modelo.__tablename__,
                        detalle={"creados": creados, "actualizados": actualizados, "cerrados": cerrados,
                                 "archivo": archivo.filename}, ip=ctx.ip)
    db.commit()
    return {"creados": creados, "actualizados": actualizados, "cerrados": cerrados}


# ---------------- Conectores ----------------
CONECTORES = ["sig", "ot", "adms", "hunter", "comercial"]


@router.get("/conectores", summary="Estado de cada conector (última lectura, registros, fallas)")
def conectores(ctx: Contexto = Depends(requiere("admin.conectores")), db: Session = Depends(get_db)):
    s = get_settings()
    res = []
    for c in CONECTORES:
        ult = db.scalar(select(ConectorEjecucion).where(ConectorEjecucion.conector == c)
                        .order_by(ConectorEjecucion.id.desc()).limit(1))
        ok = db.scalar(select(ConectorEjecucion).where(ConectorEjecucion.conector == c, ConectorEjecucion.ok.is_(True))
                       .order_by(ConectorEjecucion.id.desc()).limit(1))
        fallas = db.scalar(select(func.count()).select_from(ConectorEjecucion).where(
            ConectorEjecucion.conector == c, ConectorEjecucion.ok.is_(False),
            ConectorEjecucion.inicio >= ahora() - timedelta(days=1)))
        res.append({"conector": c, "modo": getattr(s, f"conector_{c}"), "ultima": fila(ult),
                    "ultima_exitosa": ok.fin if ok else None, "fallas_24h": fallas})
    return res


@router.get("/conectores/{conector}/ejecuciones")
def ejecuciones(conector: str, pagina: int = 1, ctx: Contexto = Depends(requiere("admin.conectores")),
                db: Session = Depends(get_db)):
    return paginar(db, select(ConectorEjecucion).where(ConectorEjecucion.conector == conector.lower())
                   .order_by(ConectorEjecucion.id.desc()), pagina, 50)


@router.post("/conectores/{conector}/ejecutar", summary="Ejecutar una lectura ahora")
def ejecutar(conector: str, ctx: Contexto = Depends(requiere("admin.conectores")), db: Session = Depends(get_db)):
    from app.services import ingesta, sig_sync

    conector = conector.lower()
    if conector == "sig":
        r = fila(sig_sync.ejecutar(db, "DEMANDA", ctx.usuario))
    elif conector == "ot":
        r = {"leidas": ingesta.sincronizar_ot(db, ahora() - timedelta(days=2), ahora() + timedelta(hours=12))}
    elif conector == "adms":
        r = {"leidos": ingesta.sincronizar_adms(db, ahora() - timedelta(days=2), ahora())}
    elif conector == "comercial":
        hoy = ahora().date().replace(day=1) - timedelta(days=1)
        r = ingesta.cargar_datos_carga(db, hoy.strftime("%Y-%m"))
    else:
        raise ErrorNegocio("Hunter se lee bajo demanda al evaluar horas extras")
    auditoria.registrar(db, "CONECTOR_EJECUTAR", usuario=ctx.usuario, entidad="conector", entidad_id=conector, ip=ctx.ip)
    db.commit()
    return r


# ---------------- Auditoría ----------------
@router.get("/auditoria")
def ver_auditoria(usuario: str | None = None, accion: str | None = None, entidad: str | None = None,
                  entidad_id: str | None = None, desde: datetime | None = None, hasta: datetime | None = None,
                  pagina: int = 1, ctx: Contexto = Depends(requiere("auditoria.ver")), db: Session = Depends(get_db)):
    q = select(Auditoria)
    if usuario:
        q = q.where(Auditoria.username == usuario)
    if accion:
        q = q.where(Auditoria.accion.like(f"{accion}%"))
    if entidad:
        q = q.where(Auditoria.entidad == entidad)
    if entidad_id:
        q = q.where(Auditoria.entidad_id == entidad_id)
    if desde:
        q = q.where(Auditoria.fecha >= desde)
    if hasta:
        q = q.where(Auditoria.fecha <= hasta)
    return paginar(db, q.order_by(Auditoria.id.desc()), pagina, 100)


@router.get("/auditoria/verificar", summary="Verifica la cadena de huellas (detecta alteraciones)")
def verificar(ctx: Contexto = Depends(requiere("auditoria.ver")), db: Session = Depends(get_db)):
    r = auditoria.verificar_cadena(db)
    auditoria.registrar(db, "AUDITORIA_VERIFICAR", usuario=ctx.usuario, detalle=r, ip=ctx.ip)
    db.commit()
    return r


_ = parametros
