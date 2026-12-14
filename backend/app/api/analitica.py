"""Módulos 2 y 3 — API de cargabilidad, riesgo y termografía."""
from __future__ import annotations

import io

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.util import fila, paginar
from app.core import auditoria
from app.core.utilidades import ErrorNegocio, no_encontrado
from app.db import get_db
from app.models import (
    Alimentador,
    CurvaTipo,
    FactorRiesgo,
    IndiceRiesgo,
    ResultadoCargabilidad,
    Termografia,
    Transformador,
    Zona,
)
from app.schemas.operaciones import TermografiaIn
from app.security.deps import Contexto, requiere
from app.services import cargabilidad, ingesta, riesgo

router = APIRouter(tags=["Módulos 2 y 3 — Cargabilidad y riesgo"])


def _periodo(db: Session, modelo, periodo: str | None) -> str | None:
    return periodo or db.scalar(select(func.max(modelo.periodo)))


@router.get("/cargabilidad/periodos")
def periodos(ctx: Contexto = Depends(requiere("carga.ver")), db: Session = Depends(get_db)):
    return list(db.scalars(select(ResultadoCargabilidad.periodo).distinct().order_by(ResultadoCargabilidad.periodo.desc())))


@router.get("/cargabilidad", summary="Analytical List Page de cargabilidad")
def lista_carga(periodo: str | None = None, zona_id: int | None = None, alimentador_id: int | None = None,
                banda: str | None = None, confianza: str | None = None, medicion: bool | None = None,
                orden: str = "fu_max", pagina: int = 1, tam: int = 50,
                ctx: Contexto = Depends(requiere("carga.ver")), db: Session = Depends(get_db)):
    periodo = _periodo(db, ResultadoCargabilidad, periodo)
    q = (select(ResultadoCargabilidad, Transformador)
         .join(Transformador, Transformador.id == ResultadoCargabilidad.transformador_id)
         .where(ResultadoCargabilidad.periodo == periodo))
    filtro = ctx.ambito.filtro(ResultadoCargabilidad.zona_id, ResultadoCargabilidad.alimentador_id)
    if filtro is not None:
        q = q.where(filtro)
    if zona_id:
        q = q.where(ResultadoCargabilidad.zona_id == zona_id)
    if alimentador_id:
        q = q.where(ResultadoCargabilidad.alimentador_id == alimentador_id)
    if banda:
        q = q.where(ResultadoCargabilidad.banda.in_(banda.split(",")))
    if confianza:
        q = q.where(ResultadoCargabilidad.confianza == confianza)
    if medicion is not None:
        q = q.where(ResultadoCargabilidad.requiere_medicion_campo.is_(medicion))
    col = {"fu_max": ResultadoCargabilidad.fu_max.desc(), "perdida_vida": ResultadoCargabilidad.faa_equivalente.desc(),
           "horas": ResultadoCargabilidad.horas_sobre_100.desc()}.get(orden, ResultadoCargabilidad.fu_max.desc())

    def conv(r, t):
        d = fila(r, excluir={"curva_dia_tipico", "curva_dia_max"})
        d["serie"], d["fases"] = t.serie, t.fases
        return d

    res = paginar(db, q.order_by(col), pagina, tam, conv)
    # Indicadores para la cabecera analítica (gráfico por banda y alimentador)
    base = select(ResultadoCargabilidad.banda, func.count()).where(ResultadoCargabilidad.periodo == periodo)
    if filtro is not None:
        base = base.where(filtro)
    if zona_id:
        base = base.where(ResultadoCargabilidad.zona_id == zona_id)
    res["periodo"] = periodo
    res["por_banda"] = {b: n for b, n in db.execute(base.group_by(ResultadoCargabilidad.banda))}
    q_al = (select(Alimentador.nombre, ResultadoCargabilidad.banda, func.count())
            .join(Alimentador, Alimentador.id == ResultadoCargabilidad.alimentador_id)
            .where(ResultadoCargabilidad.periodo == periodo))
    if filtro is not None:
        q_al = q_al.where(filtro)
    res["por_alimentador"] = [{"alimentador": a, "banda": b, "cantidad": n}
                              for a, b, n in db.execute(q_al.group_by(Alimentador.nombre, ResultadoCargabilidad.banda))]
    return res


@router.get("/cargabilidad/transformador/{transformador_id}")
def carga_trafo(transformador_id: int, ctx: Contexto = Depends(requiere("carga.ver")), db: Session = Depends(get_db)):
    res = [fila(r) for r in db.scalars(select(ResultadoCargabilidad).where(
        ResultadoCargabilidad.transformador_id == transformador_id).order_by(ResultadoCargabilidad.periodo.desc()))]
    if res and res[0]["zona_id"]:
        ctx.exige_ambito(zona_id=res[0]["zona_id"], alimentador_id=res[0]["alimentador_id"])
    return res


class Calculo(BaseModel):
    periodo: str = Field(pattern=r"^\d{4}-\d{2}$")
    traer_datos: bool = True
    alimentador_ids: list[int] | None = None


@router.post("/cargabilidad/calcular")
def calcular_carga(datos: Calculo, ctx: Contexto = Depends(requiere("carga.calcular")), db: Session = Depends(get_db)):
    cargados = ingesta.cargar_datos_carga(db, datos.periodo) if datos.traer_datos else None
    res = cargabilidad.calcular(db, datos.periodo, datos.alimentador_ids)
    auditoria.registrar(db, "CARGA_CALCULAR", usuario=ctx.usuario, detalle=res, ip=ctx.ip)
    db.commit()
    return {"datos": cargados, "resultado": res}


@router.get("/cargabilidad/curvas")
def curvas(ctx: Contexto = Depends(requiere("carga.ver")), db: Session = Depends(get_db)):
    res: dict = {}
    for c in db.scalars(select(CurvaTipo).order_by(CurvaTipo.hora)):
        res.setdefault(f"{c.categoria}|{c.temporada}|{c.tipo_dia}", [0.0] * 24)[c.hora] = float(c.valor)
    return [{"categoria": k.split("|")[0], "temporada": k.split("|")[1], "tipo_dia": k.split("|")[2], "valores": v}
            for k, v in res.items()]


@router.post("/cargabilidad/curvas/importar", summary="Importar curvas típicas medidas (Excel)")
async def importar_curvas(archivo: UploadFile = File(...), ctx: Contexto = Depends(requiere("carga.datos")),
                          db: Session = Depends(get_db)):
    """Formato: columnas categoria, temporada, tipo_dia, hora (0-23), valor."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(await archivo.read(5 * 1024 * 1024)), read_only=True, data_only=True)
    ws = wb.active
    filas = list(ws.iter_rows(values_only=True))
    enc = [str(x).strip().lower() for x in filas[0]]
    req = ["categoria", "temporada", "tipo_dia", "hora", "valor"]
    if any(c not in enc for c in req):
        raise ErrorNegocio("Columnas requeridas: " + ", ".join(req))
    n = 0
    for f in filas[1:]:
        d = dict(zip(enc, f, strict=False))
        if d["categoria"] is None:
            continue
        hora = int(d["hora"])
        if not 0 <= hora <= 23 or d["temporada"] not in ("SECA", "LLUVIOSA"):
            raise ErrorNegocio(f"Fila inválida: {f}")
        c = db.scalar(select(CurvaTipo).where(CurvaTipo.categoria == d["categoria"], CurvaTipo.temporada == d["temporada"],
                                              CurvaTipo.tipo_dia == d["tipo_dia"], CurvaTipo.hora == hora))
        if c is None:
            c = CurvaTipo(categoria=d["categoria"], temporada=d["temporada"], tipo_dia=d["tipo_dia"], hora=hora)
            db.add(c)
        c.valor, c.fuente = float(d["valor"]), f"Importado por {ctx.usuario.username}"
        n += 1
    auditoria.registrar(db, "CARGA_CURVAS_IMPORTAR", usuario=ctx.usuario, detalle={"filas": n}, ip=ctx.ip)
    db.commit()
    return {"filas": n}


# ---------------- Riesgo ----------------
@router.get("/riesgo", summary="Lista priorizada de inspección o reemplazo")
def lista_riesgo(periodo: str | None = None, zona_id: int | None = None, banda: str | None = None, pagina: int = 1,
                 tam: int = 50, ctx: Contexto = Depends(requiere("riesgo.ver")), db: Session = Depends(get_db)):
    periodo = _periodo(db, IndiceRiesgo, periodo)
    q = (select(IndiceRiesgo, Transformador).join(Transformador, Transformador.id == IndiceRiesgo.transformador_id)
         .where(IndiceRiesgo.periodo == periodo))
    filtro = ctx.ambito.filtro(IndiceRiesgo.zona_id, IndiceRiesgo.alimentador_id)
    if filtro is not None:
        q = q.where(filtro)
    if zona_id:
        q = q.where(IndiceRiesgo.zona_id == zona_id)
    if banda:
        q = q.where(IndiceRiesgo.banda.in_(banda.split(",")))

    def conv(i, t):
        d = fila(i)
        d["serie"], d["potencia_kva"], d["anio_fabricacion"] = t.serie, float(t.potencia_kva), t.anio_fabricacion
        d["subio_de_banda"] = bool(i.banda_anterior and riesgo.ORDEN_BANDAS.index(i.banda) >
                                   riesgo.ORDEN_BANDAS.index(i.banda_anterior))
        return d

    res = paginar(db, q.order_by(IndiceRiesgo.riesgo.desc(), IndiceRiesgo.probabilidad.desc()), pagina, tam, conv)
    res["periodo"] = periodo
    return res


@router.get("/riesgo/matriz", summary="Matriz de riesgo 5×5 por zona y alimentador")
def matriz(periodo: str | None = None, zona_id: int | None = None, alimentador_id: int | None = None,
           ctx: Contexto = Depends(requiere("riesgo.ver")), db: Session = Depends(get_db)):
    periodo = _periodo(db, IndiceRiesgo, periodo)
    q = (select(IndiceRiesgo.nivel_probabilidad, IndiceRiesgo.nivel_consecuencia, func.count())
         .where(IndiceRiesgo.periodo == periodo))
    filtro = ctx.ambito.filtro(IndiceRiesgo.zona_id, IndiceRiesgo.alimentador_id)
    if filtro is not None:
        q = q.where(filtro)
    if zona_id:
        q = q.where(IndiceRiesgo.zona_id == zona_id)
    if alimentador_id:
        q = q.where(IndiceRiesgo.alimentador_id == alimentador_id)
    celdas = [{"probabilidad": p, "consecuencia": c, "cantidad": n}
              for p, c, n in db.execute(q.group_by(IndiceRiesgo.nivel_probabilidad, IndiceRiesgo.nivel_consecuencia))]
    qz = (select(Zona.nombre, IndiceRiesgo.banda, func.count()).join(Zona, Zona.id == IndiceRiesgo.zona_id)
          .where(IndiceRiesgo.periodo == periodo))
    if filtro is not None:
        qz = qz.where(filtro)
    por_zona = [{"zona": z, "banda": b, "cantidad": n} for z, b, n in db.execute(qz.group_by(Zona.nombre, IndiceRiesgo.banda))]
    return {"periodo": periodo, "celdas": celdas, "por_zona": por_zona}


@router.get("/riesgo/tendencia")
def tendencia(zona_id: int | None = None, ctx: Contexto = Depends(requiere("riesgo.ver")), db: Session = Depends(get_db)):
    q = select(IndiceRiesgo.periodo, IndiceRiesgo.banda, func.count())
    filtro = ctx.ambito.filtro(IndiceRiesgo.zona_id, IndiceRiesgo.alimentador_id)
    if filtro is not None:
        q = q.where(filtro)
    if zona_id:
        q = q.where(IndiceRiesgo.zona_id == zona_id)
    return [{"periodo": p, "banda": b, "cantidad": n}
            for p, b, n in db.execute(q.group_by(IndiceRiesgo.periodo, IndiceRiesgo.banda).order_by(IndiceRiesgo.periodo))]


@router.get("/riesgo/transformador/{transformador_id}", summary="Puntaje con los factores que lo explican")
def riesgo_trafo(transformador_id: int, ctx: Contexto = Depends(requiere("riesgo.ver")), db: Session = Depends(get_db)):
    idx = db.scalar(select(IndiceRiesgo).where(IndiceRiesgo.transformador_id == transformador_id)
                    .order_by(IndiceRiesgo.periodo.desc()).limit(1))
    if idx is None:
        raise no_encontrado("Índice de riesgo")
    ctx.exige_ambito(zona_id=idx.zona_id, alimentador_id=idx.alimentador_id) if idx.zona_id else None
    d = fila(idx)
    d["factores"] = [fila(f) for f in db.scalars(select(FactorRiesgo).where(FactorRiesgo.indice_id == idx.id)
                                                 .order_by(FactorRiesgo.aporte.desc()))]
    d["historial"] = [{"periodo": i.periodo, "riesgo": float(i.riesgo), "banda": i.banda} for i in db.scalars(
        select(IndiceRiesgo).where(IndiceRiesgo.transformador_id == transformador_id).order_by(IndiceRiesgo.periodo))]
    return d


class CalculoRiesgo(BaseModel):
    periodo: str = Field(pattern=r"^\d{4}-\d{2}$")
    zona_id: int | None = None


@router.post("/riesgo/calcular")
def calcular_riesgo(datos: CalculoRiesgo, ctx: Contexto = Depends(requiere("riesgo.calcular")),
                    db: Session = Depends(get_db)):
    res = riesgo.calcular(db, datos.periodo, datos.zona_id)
    auditoria.registrar(db, "RIESGO_CALCULAR", usuario=ctx.usuario, detalle=res, ip=ctx.ip)
    db.commit()
    return res


@router.get("/riesgo/modelos", summary="Disponibilidad de historia para modelos de aprendizaje automático")
def modelos(ctx: Contexto = Depends(requiere("riesgo.ver")), db: Session = Depends(get_db)):
    return riesgo.historia_disponible(db)


@router.post("/termografias", summary="Registrar informe de termografía (clasificación NETA automática)")
def termografia(datos: TermografiaIn, ctx: Contexto = Depends(requiere("termografia.registrar")),
                db: Session = Depends(get_db)):
    if datos.transformador_id and db.get(Transformador, datos.transformador_id) is None:
        raise no_encontrado("Transformador")
    t = Termografia(**datos.model_dump(), clasificacion_neta=riesgo.clasificar_neta(datos.delta_t_c, datos.comparacion),
                    registrado_por=ctx.usuario.id)
    db.add(t)
    db.flush()
    auditoria.registrar(db, "TERMOGRAFIA_REGISTRAR", usuario=ctx.usuario, entidad="termografia", entidad_id=t.id,
                        ip=ctx.ip)
    db.commit()
    return fila(t)


@router.get("/termografias")
def termografias(transformador_id: int | None = None, ctx: Contexto = Depends(requiere("riesgo.ver", "termografia.registrar")),
                 db: Session = Depends(get_db)):
    q = select(Termografia).order_by(Termografia.fecha.desc())
    if transformador_id:
        q = q.where(Termografia.transformador_id == transformador_id)
    return [fila(t) for t in db.scalars(q.limit(200))]
