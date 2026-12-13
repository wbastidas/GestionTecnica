"""Prueba de punta a punta del conector SIG contra Oracle 11gR2 (contenedor Oracle XE 11g con un esquema que imita
ArcGIS + ST_GEOMETRY: infra/pruebas/oracle11g/esquema_sig.sql). Datos ficticios.

Preparación (una vez):
    docker run -d --name gt-oracle11 -p 127.0.0.1:1521:1521 -e ORACLE_PASSWORD=<clave> gvenzl/oracle-xe:11-slim
    docker cp infra/pruebas/oracle11g/esquema_sig.sql gt-oracle11:/tmp/ && \\
      docker exec gt-oracle11 sqlplus -s system/<clave>@localhost/XE @/tmp/esquema_sig.sql
    Cliente Oracle 11.2+ (modo thick): en Linux, carpeta con libclntsh.so en LD_LIBRARY_PATH; en Windows,
    Oracle Instant Client 19 en GT_ORACLE_CLIENTE_DIR.

Ejecución (desde backend/):
    GT_ORACLE_CLIENTE_DIR=/ruta/cliente LD_LIBRARY_PATH=/ruta/cliente ORACLE_SYSTEM_CLAVE=<clave> \\
        python ../infra/pruebas/sig_oracle11g.py

Comprueba: modo thick y versión 11.2; usuario de solo lectura (no puede escribir); carga inicial completa desde las
vistas _EVW con WKT (extproc disponible); verificación sin cambios = 0 alarmas; paso automático a MINX/MINY cuando
falta extproc; detección de un transformador movido en el SIG sin respaldo en el sistema (alarma).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

DIR = tempfile.mkdtemp(prefix="gt-sig11g-")
os.environ.update({
    "GT_ENTORNO": "pruebas", "GT_AUTH_MODE": "dev", "GT_DATABASE_URL": f"sqlite:///{DIR}/gestion.db",
    "GT_CONECTOR_SIG": "real", "GT_STORAGE_LOCAL_DIR": f"{DIR}/archivos", "GT_DIR_SECRETOS": f"{DIR}/no-hay",
    "GT_SIG_DATABASE_URL": os.environ.get(
        "GT_SIG_DATABASE_URL", "oracle+oracledb://lector_sig:lector-pruebas@127.0.0.1:1521/?service_name=XE"),
})
os.environ.setdefault("GT_ARCHIVO_ENV", f"{DIR}/no-hay.env")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

import oracledb  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402

resultados: list[tuple[str, bool, str]] = []


def comprobar(nombre: str, condicion: bool, detalle: str = "") -> None:
    resultados.append((nombre, bool(condicion), detalle))
    print(("✓ " if condicion else "✗ ") + nombre + (f" — {detalle}" if detalle else ""))


def admin_oracle():
    return oracledb.connect(user="system", password=os.environ["ORACLE_SYSTEM_CLAVE"], dsn="127.0.0.1:1521/XE")


def extproc(valor: int) -> None:
    with admin_oracle() as c:
        c.cursor().execute("UPDATE sde.prueba_config SET extproc = :v", v=valor)
        c.commit()


def main() -> int:
    from alembic import command
    from alembic.config import Config

    from app.connectors.reales import sig_geodatabase
    from app.db import SessionLocal
    from app.models import Poste, SigTransformador, SyncDiferencia, Transformador
    from app.seed.base import sembrar_base
    from app.services import sig_sync

    # Modo thick antes de cualquier conexión (también la de administración de la prueba)
    sig_geodatabase.preparar_cliente_oracle(os.environ.get("GT_ORACLE_CLIENTE_DIR", ""))
    os.chdir(Path(__file__).resolve().parents[2] / "backend")
    command.upgrade(Config("alembic.ini"), "head")
    with SessionLocal() as s:
        sembrar_base(s)
        s.commit()
    extproc(1)

    sig = sig_geodatabase.SigGeodatabase()
    with sig.engine.connect() as c:
        version = c.execute(text("SELECT version FROM product_component_version WHERE product LIKE 'Oracle%'")).scalar()
    comprobar("Modo thick de python-oracledb", not oracledb.is_thin_mode(),
              "cliente " + ".".join(map(str, oracledb.clientversion())))
    comprobar("Servidor Oracle 11gR2", version.startswith("11.2"), version)

    try:
        with sig.engine.begin() as c:
            c.execute(text("DELETE FROM sig.poste_evw WHERE objectid = 1"))
        comprobar("Usuario del SIG de solo lectura", False, "¡pudo borrar!")
    except Exception as e:  # noqa: BLE001
        comprobar("Usuario del SIG de solo lectura", "ORA-01031" in str(e) or "ORA-00942" in str(e),
                  str(e).splitlines()[0][:70])

    postes = sig.postes()
    comprobar("Lectura de postes con WKT (st_astext)", len(postes) == 250
              and postes[0].geometria_wkt.startswith("POINT"), postes[0].geometria_wkt)
    muestra = sig.muestra("clientes", 3)
    comprobar("Muestra con ROWNUM (Oracle 11g sin FETCH FIRST)", len(muestra) == 3)

    with SessionLocal() as s:
        ej = sig_sync.ejecutar(s, "INICIAL")
        s.commit()
        n_trafos = s.scalar(select(func.count()).select_from(Transformador))
        n_postes = s.scalar(select(func.count()).select_from(Poste))
        p = s.scalar(select(Poste).where(Poste.codigo == "PMIL00010"))
        comprobar("Carga inicial desde Oracle", ej.estado == "OK" and n_trafos == 50 and n_postes == 250,
                  f"estado={ej.estado} transformadores={n_trafos} postes={n_postes} {ej.error or ''}")
        comprobar("Coordenadas UTM 17S → lat/lon (Milagro)", p is not None and -2.3 < float(p.lat) < -2.0
                  and -79.7 < float(p.lon) < -79.4, f"{p.lat}, {p.lon}" if p else "sin poste")

    extproc(0)  # el listener del SIG pierde el extproc: el conector debe seguir funcionando
    sig_geodatabase._MODO_GEOM.clear()
    with SessionLocal() as s:
        ej = sig_sync.ejecutar(s, "PROGRAMADA")
        s.commit()
        comprobar("Verificación sin extproc (MINX/MINY) y sin cambios = 0 alarmas",
                  ej.estado == "OK" and ej.alarmas_creadas == 0, f"estado={ej.estado} alarmas={ej.alarmas_creadas} "
                  f"modo={list(sig_geodatabase._MODO_GEOM.values())} {ej.error or ''}")

    # Alguien mueve en el SIG un transformador a otro poste sin que haya un movimiento en el sistema
    with admin_oracle() as c:
        c.cursor().execute("UPDATE sig.transformador SET poste_globalid = '{P000011}', "
                           "last_edited_date = SYS_EXTRACT_UTC(SYSTIMESTAMP) WHERE codigo = 'T-P10'")
        c.commit()
    with SessionLocal() as s:
        ej = sig_sync.ejecutar(s, "PROGRAMADA")
        s.commit()
        alarmas = s.scalars(select(SyncDiferencia).where(SyncDiferencia.ejecucion_id == ej.id)).all()
        st = s.scalar(select(SigTransformador).where(SigTransformador.codigo_sig == "T-P10",
                                                     SigTransformador.vigente.is_(True)))
        comprobar("Cambio en el SIG sin respaldo → alarma", ej.estado == "OK" and ej.alarmas_creadas >= 1,
                  f"alarmas={[a.tipo for a in alarmas]} poste_sig={st.poste_codigo_sig if st else None}")
    extproc(1)

    fallos = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(fallos)}/{len(resultados)} comprobaciones correctas")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
