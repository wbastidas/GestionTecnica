"""Almacenamiento de archivos en MinIO (S3) con verificación de tipo por contenido, antivirus,
recodificación de imágenes, huella SHA-256 y enlaces firmados de pocos minutos."""
from __future__ import annotations

import hashlib
import io
import logging
import os
import socket
import struct
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import ExifTags, Image
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.utilidades import ErrorNegocio
from app.models import Archivo

log = logging.getLogger("archivos")

BUCKETS = {
    "fotos-activos": {"bloqueo": True},
    "informes-termografia": {"bloqueo": True},
    "evidencias-he": {"bloqueo": True},
    "incidentes-media": {"bloqueo": False},
    "documentos": {"bloqueo": True},
}

TIPOS_PERMITIDOS = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


def detectar_tipo(datos: bytes) -> str | None:
    """Tipo verificado por contenido (números mágicos), no por la extensión ni el encabezado."""
    if datos[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    if datos[:5] == b"%PDF-":
        return "application/pdf"
    return None


def _gps_exif(img: Image.Image) -> tuple[float | None, float | None, datetime | None]:
    try:
        exif = img.getexif()
    except Exception:  # noqa: BLE001 — EXIF de una imagen no confiable: cualquier falla significa "sin GPS"
        return None, None, None
    fecha = None
    raw_fecha = exif.get(306)
    if raw_fecha:
        try:
            fecha = datetime.strptime(str(raw_fecha), "%Y:%m:%d %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=-5)))
        except ValueError:
            fecha = None
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo) if hasattr(ExifTags, "IFD") else {}
    if not gps or 2 not in gps or 4 not in gps:
        return None, None, fecha

    def _dec(v, ref):
        d, m, s = (float(x) for x in v)
        r = d + m / 60 + s / 3600
        return -r if ref in ("S", "W") else r

    try:
        return _dec(gps[2], gps.get(1, "N")), _dec(gps[4], gps.get(3, "E")), fecha
    except Exception:  # noqa: BLE001 — datos GPS mal formados en la imagen
        return None, None, fecha


def recodificar_imagen(datos: bytes, tipo: str) -> tuple[bytes, str, tuple]:
    """Recodifica la imagen (elimina contenido incrustado y metadatos) y devuelve GPS de EXIF."""
    try:
        img = Image.open(io.BytesIO(datos))
        img.verify()
        img = Image.open(io.BytesIO(datos))
    except Exception as e:
        raise ErrorNegocio("La imagen está dañada o no es válida", "archivo_invalido") from e
    gps = _gps_exif(img)
    if max(img.size) > 4096:
        img.thumbnail((4096, 4096))
    salida = io.BytesIO()
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.save(salida, format="JPEG", quality=88, optimize=True)
    return salida.getvalue(), "image/jpeg", gps


def escanear_antivirus(datos: bytes) -> None:
    """Examina el archivo antes de guardarlo. Motor según GT_ANTIVIRUS: clamav, defender o ninguno."""
    motor = get_settings().antivirus_efectivo
    if motor == "clamav":
        _escanear_clamav(datos)
    elif motor == "defender":
        _escanear_defender(datos)


def _escanear_clamav(datos: bytes) -> None:
    s = get_settings()
    try:
        with socket.create_connection((s.clamav_host, s.clamav_port), timeout=30) as sock:
            sock.sendall(b"zINSTREAM\0")
            for i in range(0, len(datos), 8192):
                trozo = datos[i:i + 8192]
                sock.sendall(struct.pack("!L", len(trozo)) + trozo)
            sock.sendall(struct.pack("!L", 0))
            respuesta = sock.recv(4096).decode(errors="replace")
    except OSError as e:
        log.error("ClamAV no responde: %s", e)
        raise ErrorNegocio("No se pudo verificar el archivo con el antivirus", "antivirus") from e
    if "FOUND" in respuesta:
        raise ErrorNegocio("El archivo contiene malware y fue rechazado", "malware")
    if "OK" not in respuesta:
        raise ErrorNegocio("No se pudo verificar el archivo con el antivirus", "antivirus")


def _escanear_defender(datos: bytes) -> None:
    """Microsoft Defender (incluido en Windows Server 2016+): MpCmdRun -Scan -ScanType 3 -File.

    Códigos de salida: 0 sin amenazas, 2 amenaza encontrada; otro = error. Si la protección en tiempo real
    elimina el archivo al escribirlo, también se trata como malware. El archivo temporal se borra siempre."""
    import subprocess  # nosec B404 - se ejecuta un binario fijo de la configuración, sin shell

    s = get_settings()
    carpeta = Path(s.antivirus_temporal)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{uuid.uuid4().hex}.bin"
    try:
        try:
            ruta.write_bytes(datos)
        except OSError as e:  # el antivirus en tiempo real bloqueó la escritura
            raise ErrorNegocio("El archivo contiene malware y fue rechazado", "malware") from e
        try:
            r = subprocess.run(  # nosec B603 - argumentos en lista, ruta generada por el sistema
                [s.defender_exe, "-Scan", "-ScanType", "3", "-File", str(ruta.resolve()), "-DisableRemediation"],
                capture_output=True, timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.error("Microsoft Defender no respondió: %s", e)
            raise ErrorNegocio("No se pudo verificar el archivo con el antivirus", "antivirus") from e
        if r.returncode == 2 or not ruta.exists():
            raise ErrorNegocio("El archivo contiene malware y fue rechazado", "malware")
        if r.returncode != 0:
            log.error("Microsoft Defender código %s: %s", r.returncode, r.stdout[-500:])
            raise ErrorNegocio("No se pudo verificar el archivo con el antivirus", "antivirus")
    finally:
        ruta.unlink(missing_ok=True)


class _Local:
    """Almacenamiento en disco local: desarrollo, pruebas y Windows Server (volumen cifrado con BitLocker,
    con respaldo diario; ver docs/windows-server.md). Los archivos solo se entregan con enlace firmado."""

    def __init__(self, base: str):
        self.base = Path(base)

    def poner(self, bucket: str, clave: str, datos: bytes, tipo: str) -> None:
        p = self.base / bucket
        p.mkdir(parents=True, exist_ok=True)
        destino = p / clave
        if destino.resolve().parent != p.resolve():
            raise ErrorNegocio("Nombre de archivo no permitido", "archivo_invalido")
        temporal = destino.with_suffix(destino.suffix + ".parcial")
        temporal.write_bytes(datos)
        os.replace(temporal, destino)  # atómico también en Windows: nunca queda un archivo a medias

    def leer(self, bucket: str, clave: str) -> bytes:
        return (self.base / bucket / clave).read_bytes()

    def url_firmada(self, bucket: str, clave: str, minutos: int) -> str:
        from itsdangerous import URLSafeTimedSerializer

        token = URLSafeTimedSerializer(get_settings().secret_key, salt="archivo").dumps([bucket, clave])
        return f"/api/archivos/local/{token}"


class _MinIO:
    def __init__(self):
        from minio import Minio
        from minio.commonconfig import GOVERNANCE
        from minio.objectlockconfig import DAYS, ObjectLockConfig

        s = get_settings()
        self.c = Minio(s.minio_endpoint, access_key=s.minio_access_key, secret_key=s.minio_secret_key,
                       secure=s.minio_secure, region=s.minio_region)
        # Firmante con el host público: la firma no requiere conexión y el navegador descarga directo
        self.firmante = Minio(s.minio_endpoint_publico, access_key=s.minio_access_key,
                              secret_key=s.minio_secret_key, secure=s.minio_publico_seguro, region=s.minio_region)
        for b, cfg in BUCKETS.items():
            if not self.c.bucket_exists(b):
                self.c.make_bucket(b, object_lock=cfg["bloqueo"])
                if cfg["bloqueo"]:
                    # Retención de evidencias: no se pueden sobrescribir ni borrar durante 10 años
                    self.c.set_object_lock_config(b, ObjectLockConfig(GOVERNANCE, 3650, DAYS))
                else:
                    from minio.versioningconfig import ENABLED, VersioningConfig

                    self.c.set_bucket_versioning(b, VersioningConfig(ENABLED))
            if s.minio_cifrado:
                # Cifrado en reposo de cada objeto nuevo (SSE-S3); idempotente en cada arranque
                from minio.sseconfig import Rule, SSEConfig

                try:
                    self.c.set_bucket_encryption(b, SSEConfig(Rule.new_sse_s3_rule()))
                except Exception as e:  # noqa: BLE001
                    if s.es_produccion:
                        raise RuntimeError(f"No se pudo activar el cifrado del bucket {b}: {e}") from e
                    log.warning("Cifrado del bucket %s no disponible: %s", b, e)

    def poner(self, bucket, clave, datos, tipo):
        self.c.put_object(bucket, clave, io.BytesIO(datos), len(datos), content_type=tipo)

    def leer(self, bucket, clave):
        r = self.c.get_object(bucket, clave)
        try:
            return r.read()
        finally:
            r.close()
            r.release_conn()

    def url_firmada(self, bucket, clave, minutos):
        return self.firmante.presigned_get_object(bucket, clave, expires=timedelta(minutes=minutos))


_backend = None


def backend():
    global _backend
    if _backend is None:
        s = get_settings()
        _backend = _MinIO() if s.storage_backend == "minio" else _Local(s.storage_local_dir)
    return _backend


def guardar(db: Session, datos: bytes, *, bucket: str, usuario_id: int, nombre: str | None = None,
            lat: float | None = None, lon: float | None = None, precision: float | None = None,
            fecha_captura: datetime | None = None, permitir_pdf: bool = True) -> Archivo:
    s = get_settings()
    if bucket not in BUCKETS:
        raise ErrorNegocio("Destino de archivo inválido")
    if len(datos) == 0 or len(datos) > s.archivo_max_mb * 1024 * 1024:
        raise ErrorNegocio(f"El archivo debe pesar entre 1 byte y {s.archivo_max_mb} MB", "archivo_tamano")
    tipo = detectar_tipo(datos)
    if tipo is None or tipo not in TIPOS_PERMITIDOS or (tipo == "application/pdf" and not permitir_pdf):
        raise ErrorNegocio("Tipo de archivo no permitido (solo JPEG, PNG, WEBP o PDF)", "archivo_tipo")
    escanear_antivirus(datos)
    if tipo.startswith("image/"):
        datos, tipo, (elat, elon, efecha) = recodificar_imagen(datos, tipo)
        lat = lat if lat is not None else elat
        lon = lon if lon is not None else elon
        fecha_captura = fecha_captura or efecha
    sha = hashlib.sha256(datos).hexdigest()
    clave = f"{uuid.uuid4()}"  # nombre de objeto aleatorio
    backend().poner(bucket, clave, datos, tipo)
    arch = Archivo(bucket=bucket, clave=clave, sha256=sha, tipo_mime=tipo, tamano=len(datos),
                   nombre_original=(os.path.basename(nombre)[:200] if nombre else None), lat=lat, lon=lon,
                   gps_precision_m=precision, fecha_captura=fecha_captura, usuario_id=usuario_id)
    db.add(arch)
    db.flush()
    return arch


def url_firmada(arch: Archivo) -> str:
    return backend().url_firmada(arch.bucket, arch.clave, get_settings().minio_url_firmada_minutos)
