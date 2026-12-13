"""Prueba la conexión de solo lectura con la geodatabase del SIG (ArcGIS sobre Oracle 11gR2 o SQL Server).

    python -m app.herramientas.probar_sig              # usa GT_SIG_DATABASE_URL, GT_ORACLE_CLIENTE_DIR, mapeo
    python -m app.herramientas.probar_sig --filas 3    # muestra 3 filas de cada vista

Informa, sin escribir nada en el SIG:
1. versión del servidor y del cliente Oracle (modo thick o thin);
2. si las funciones ST_GEOMETRY (sde.st_astext) funcionan o hay que leer MINX/MINY (sin extproc);
3. por cada vista del mapeo: si existe, cuántas filas tiene, qué columnas del mapeo faltan y unas filas de muestra
   (sin datos personales: en clientes, cédula, teléfono y nombre se enmascaran).
Úsela al instalar, tras cambiar el mapeo (GT_SIG_MAPEO_ARCHIVO) y cuando la verificación nocturna falle.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from sqlalchemy import text

SENSIBLES = {"cedula", "telefono", "nombre"}


def _enmascarar(fila: dict[str, Any], personales: bool = True) -> dict[str, Any]:
    """Recorta la geometría y, en la vista de clientes, enmascara cédula, teléfono y nombre."""
    res = {}
    for k, v in fila.items():
        if personales and k in SENSIBLES and v:
            s = str(v)
            res[k] = s[:2] + "…" if len(s) > 2 else "…"
        elif k == "geometria_wkt" and v:
            res[k] = str(v)[:80]
        else:
            res[k] = v if isinstance(v, int | float | str | type(None)) else str(v)
    return res


def diagnosticar(filas: int = 3) -> dict[str, Any]:
    from app.connectors.reales.sig_geodatabase import SigGeodatabase

    sig = SigGeodatabase()
    informe: dict[str, Any] = {"dialecto": sig.dialecto, "vistas": {}}
    with sig.engine.connect() as c:
        if sig.dialecto == "oracle":
            import oracledb

            informe["cliente_oracle"] = ("thick " + ".".join(map(str, oracledb.clientversion()))
                                         if not oracledb.is_thin_mode() else "thin (solo Oracle 12.1+)")
            informe["servidor"] = c.execute(text(
                "SELECT version FROM product_component_version WHERE product LIKE 'Oracle%' AND ROWNUM = 1")).scalar()
            try:
                c.execute(text("SELECT sde.st_astext(sde.st_point(1, 2, 0)) FROM dual")).scalar()
                informe["st_geometry"] = "sde.st_astext disponible (extproc configurado)"
            except Exception as e:  # noqa: BLE001
                informe["st_geometry"] = (f"sde.st_astext NO disponible ({str(e).splitlines()[0][:90]}); se leerán "
                                          "las coordenadas MINX/MINY (capas de puntos)")
        else:
            informe["servidor"] = c.execute(text("SELECT @@VERSION")).scalar()
    for clave, cfg in sig.mapeo["vistas"].items():
        r: dict[str, Any] = {"vista": cfg["vista"]}
        try:
            with sig.engine.connect() as c:
                r["filas"] = c.execute(text(f"SELECT COUNT(*) FROM {cfg['vista']}")).scalar()  # nosec B608
                columnas = _columnas(c, sig.dialecto, cfg["vista"])
            esperadas = list(cfg["campos"].values()) + list(cfg.get("extra", {}).values())
            esperadas += [x for x in (cfg.get("geom"), cfg.get("fecha_edicion")) if x]
            if columnas:
                r["columnas_faltantes"] = [x for x in esperadas if x.upper() not in columnas]
            r["muestra"] = [_enmascarar(f, personales=clave == "clientes") for f in sig.muestra(clave, filas)]
            r["estado"] = "ok" if not r.get("columnas_faltantes") else "revisar mapeo"
        except Exception as e:  # noqa: BLE001
            r["estado"] = "error"
            r["error"] = str(e).splitlines()[0][:200]
        informe["vistas"][clave] = r
    informe["geometria_modo_usado"] = sig._modo_geom
    informe["correcto"] = all(v["estado"] == "ok" for v in informe["vistas"].values())
    return informe


def _columnas(c, dialecto: str, vista: str) -> set[str]:
    duenio, _, nombre = vista.upper().rpartition(".")
    if dialecto == "oracle":
        sql = "SELECT column_name FROM all_tab_columns WHERE table_name = :n" + (" AND owner = :o" if duenio else "")  # nosec B608
    else:
        sql = ("SELECT UPPER(column_name) FROM information_schema.columns WHERE UPPER(table_name) = :n"
               + (" AND UPPER(table_schema) = :o" if duenio else ""))  # nosec B608 - solo texto fijo
    return {r[0] for r in c.execute(text(sql), {"n": nombre, "o": duenio})}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Prueba la conexión con el SIG")
    p.add_argument("--filas", type=int, default=3)
    a = p.parse_args(argv)
    informe = diagnosticar(a.filas)
    print(json.dumps(informe, ensure_ascii=False, indent=2, default=str))
    return 0 if informe["correcto"] else 1


if __name__ == "__main__":
    sys.exit(main())
