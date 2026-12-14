"""Crea usuarios FICTICIOS para pruebas de carga (carga.jefe.001, carga.guardia.001, ...). Solo para bases de
prueba en modo desarrollo: nunca en producción (el inicio de sesión de desarrollo está deshabilitado allí).

    GT_DATABASE_URL=sqlite:///ruta/prueba.db python infra/pruebas/usuarios_carga.py 300
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.config import get_settings
from app.db import SessionLocal
from app.models import Usuario, Zona
from app.seed.base import asignar
from sqlalchemy import select

PERFILES = [("jefe", ["JEFE"], "ZONA"), ("operador", ["OPERADOR"], "UN"), ("guardia", ["GUARDIA"], "UN"),
            ("director", ["DIRECTOR"], "UN")]


def main(total: int) -> None:
    if get_settings().es_produccion:
        raise SystemExit("No se crean usuarios de carga en producción")
    with SessionLocal() as db:
        zonas = [z.id for z in db.scalars(select(Zona))]
        for i in range(1, total + 1):
            nombre, roles, nivel = PERFILES[i % len(PERFILES)]
            username = f"carga.{nombre}.{i:03d}"
            u = db.scalar(select(Usuario).where(Usuario.username == username))
            if u is None:
                u = Usuario(username=username, nombre=f"Usuario de carga {i} (ficticio)", activo=True)
                db.add(u)
                db.flush()
            asignar(db, u, roles, [(nivel, zonas[i % len(zonas)] if nivel == "ZONA" else None)])
        db.commit()
    print(f"{total} usuarios de carga listos")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
