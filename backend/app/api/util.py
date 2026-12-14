from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.core.utilidades import enmascarar

DATOS_PERSONALES = {"cedula", "telefono"}


def fila(obj: Any, excluir: set[str] | None = None, ver_personales: bool = False) -> dict[str, Any] | None:
    if obj is None:
        return None
    d: dict[str, Any] = {}
    for c in inspect(obj).mapper.column_attrs:
        if excluir and c.key in excluir:
            continue
        v = getattr(obj, c.key)
        if isinstance(v, Decimal):
            v = float(v)
        if c.key in DATOS_PERSONALES and not ver_personales:
            v = enmascarar(v)
        d[c.key] = v
    return d


def paginar(db: Session, q, pagina: int = 1, tam: int = 50, conv=fila) -> dict[str, Any]:
    tam = max(1, min(tam, 500))
    pagina = max(1, pagina)
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    filas = db.execute(q.limit(tam).offset((pagina - 1) * tam))
    items = []
    for r in filas:
        items.append(conv(r[0]) if len(r) == 1 else conv(*r))
    return {"total": total, "pagina": pagina, "tam": tam, "items": items}
