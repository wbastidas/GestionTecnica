"""Respaldo en caliente de las bases SQLite del piloto (sin detener los servicios).

    python -m app.herramientas.respaldo_sqlite --destino D:\\Respaldos\\GestionTecnica --conservar 30

- Usa la API de respaldo de SQLite: copia consistente aunque la API esté escribiendo (no copie el .db con el
  Explorador ni con robocopy mientras los servicios corren: el archivo -wal quedaría fuera).
- Verifica la copia con PRAGMA integrity_check y la comprime (.db.gz) con su huella SHA-256 al lado.
- Conserva los N respaldos más recientes. Los archivos adjuntos (fotos, documentos) se respaldan aparte con
  robocopy /MIR (ver infra/windows/respaldo.ps1), porque no cambian una vez guardados.
Las tareas programadas de Windows las crea infra/windows/instalar.ps1: la base cada hora (objetivo de pérdida
máxima de datos, RPO, de 1 hora; se conservan 48) y el respaldo completo con adjuntos todos los días a las 01:30.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path


def _ruta_sqlite(url: str) -> Path | None:
    if not url.startswith("sqlite:///"):
        return None
    return Path(url[len("sqlite:///"):])


def respaldar(origen: Path, carpeta: Path, conservar: int) -> dict:
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    copia = carpeta / f"{origen.stem}-{marca}.db"
    # Ojo: «with sqlite3.connect(...)» confirma la transacción pero NO cierra la conexión; en Windows un archivo
    # abierto no se puede borrar. Por eso cada conexión se cierra explícitamente (closing).
    with closing(sqlite3.connect(f"file:{origen}?mode=ro", uri=True)) as fuente, \
            closing(sqlite3.connect(copia)) as dest:
        # En un solo paso: si se copiara por tramos, cada escritura de otro proceso reinicia la copia y con
        # escrituras continuas podría no terminar nunca. En WAL la lectura en un paso no bloquea a los escritores.
        fuente.backup(dest)
        dest.execute("PRAGMA journal_mode=DELETE")  # la copia es un solo archivo, sin -wal ni -shm
    with closing(sqlite3.connect(copia)) as c:
        estado = c.execute("PRAGMA integrity_check").fetchone()[0]
    if estado != "ok":
        copia.unlink(missing_ok=True)
        raise RuntimeError(f"La copia de {origen} no pasó la verificación de integridad: {estado}")
    comprimido = copia.with_suffix(".db.gz")
    h = hashlib.sha256()
    with open(copia, "rb") as e, gzip.open(comprimido, "wb", compresslevel=6) as s:
        for trozo in iter(lambda: e.read(1024 * 1024), b""):
            h.update(trozo)
            s.write(trozo)
    copia.unlink()
    comprimido.with_suffix(".gz.sha256").write_text(f"{h.hexdigest()}  {copia.name}\n", encoding="ascii")
    previos = sorted(carpeta.glob(f"{origen.stem}-*.db.gz"))
    for viejo in previos[:-conservar] if conservar > 0 else []:
        viejo.unlink(missing_ok=True)
        viejo.with_suffix(".gz.sha256").unlink(missing_ok=True)
    return {"origen": str(origen), "respaldo": str(comprimido), "sha256": h.hexdigest(),
            "tamano_mb": round(comprimido.stat().st_size / 1e6, 2)}


def restaurar(respaldo: Path, destino: Path) -> None:
    """Descomprime un respaldo sobre `destino` (con los servicios DETENIDOS)."""
    if destino.exists():
        shutil.move(destino, destino.with_suffix(f".antes-de-restaurar-{datetime.now():%Y%m%d%H%M%S}"))
    for extra in (destino.with_name(destino.name + "-wal"), destino.with_name(destino.name + "-shm")):
        extra.unlink(missing_ok=True)
    with gzip.open(respaldo, "rb") as e, open(destino, "wb") as s:
        shutil.copyfileobj(e, s)


def main(argv: list[str] | None = None) -> int:
    from app.config import get_settings

    p = argparse.ArgumentParser(description="Respaldo en caliente de las bases SQLite")
    p.add_argument("--destino", required=True)
    p.add_argument("--conservar", type=int, default=30)
    p.add_argument("--restaurar", metavar="ARCHIVO_GZ", help="Restaura este respaldo sobre la base configurada")
    a = p.parse_args(argv)
    cfg = get_settings()
    base = _ruta_sqlite(cfg.database_url)
    if base is None:
        print("La base configurada no es SQLite: use el respaldo del motor (mariadb-backup, pg_dump...)",
              file=sys.stderr)
        return 2
    if a.restaurar:
        restaurar(Path(a.restaurar), base)
        print(json.dumps({"restaurado": a.restaurar, "en": str(base)}, ensure_ascii=False))
        return 0
    resultados = [respaldar(base, Path(a.destino), a.conservar)]
    print(json.dumps(resultados, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
