"""Configuración de la aplicación (variables de entorno, nunca en el código)."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Secretos en archivos (Docker/Podman secrets o un agente de HashiCorp Vault que los escribe en disco): un archivo por
# variable, con el mismo nombre (p. ej. /run/secrets/GT_SECRET_KEY). Se usan si la variable no está en el entorno
# ni en .env: para usarlos, quite la variable de .env.
DIR_SECRETOS = os.environ.get("GT_DIR_SECRETOS", "/run/secrets")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="GT_", extra="ignore",
                                      secrets_dir=DIR_SECRETOS if os.path.isdir(DIR_SECRETOS) else None)

    entorno: Literal["desarrollo", "pruebas", "produccion"] = "desarrollo"
    nombre_unidad: str = "UN Milagro"
    codigo_unidad: str = "MIL"
    zona_horaria: str = "America/Guayaquil"

    # Base de datos
    database_url: str = "mysql+pymysql://gestion:gestion@localhost:3306/gestion?charset=utf8mb4"

    # Redis (sesiones, límites de petición, Celery)
    redis_url: str = "redis://localhost:6379/0"
    usar_redis: bool = False  # en desarrollo/pruebas se puede usar memoria

    # Almacenamiento de archivos
    storage_backend: Literal["minio", "local"] = "local"
    storage_local_dir: str = "datos-locales/archivos"  # solo desarrollo y pruebas; producción exige MinIO
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = ""
    minio_secret_key: str = ""
    minio_secure: bool = False
    # Dirección pública de MinIO para las URL firmadas (Nginx la publica conservando el Host)
    minio_endpoint_publico: str = "localhost:9443"
    minio_publico_seguro: bool = True
    minio_region: str = "us-east-1"
    minio_url_firmada_minutos: int = 5
    minio_cifrado: bool = False  # SSE-S3 por bucket (requiere MINIO_KMS_SECRET_KEY en el servidor MinIO)
    archivo_max_mb: int = 15
    clamav_host: str = ""  # vacío = sin antivirus (solo desarrollo)
    clamav_port: int = 3310

    # Identidad
    auth_mode: Literal["oidc", "dev"] = "dev"
    oidc_issuer: str = "http://localhost:8080/realms/cnel"
    oidc_issuer_interno: str = ""  # URL alcanzable desde la API (red interna)
    oidc_client_id: str = "gestion-tecnica"
    oidc_client_secret: str = ""
    oidc_redirect_uri: str = "https://localhost/api/auth/callback"
    oidc_exigir_mfa: bool = True  # exige claim amr con otp/webauthn
    url_publica: str = "https://localhost"
    # Mapa base (teselas raster). Vacío = mapa sin fondo. CNEL puede usar su propio servidor de teselas.
    mapa_teselas_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"

    secret_key: str = Field(default="cambie-esta-clave-en-produccion-0123456789")
    sesion_inactividad_min: int = 30
    sesion_rotacion_min: int = 10
    sesion_max_horas: int = 12
    cookie_secure: bool = True

    # Límite de peticiones por usuario (por minuto)
    limite_peticiones_usuario: int = 300

    # Conectores: "simulado" o "real"
    conector_sig: Literal["simulado", "real"] = "simulado"
    conector_ot: Literal["simulado", "real"] = "simulado"
    conector_adms: Literal["simulado", "real"] = "simulado"
    conector_hunter: Literal["simulado", "real"] = "simulado"
    conector_comercial: Literal["simulado", "real"] = "simulado"

    sig_database_url: str = ""  # oracle+oracledb://... o mssql+pyodbc://...
    sig_epsg_origen: int = 32717
    sig_mapeo_archivo: str = ""  # JSON con nombres de vistas y campos
    ot_api_url: str = ""
    ot_api_token: str = ""
    adms_api_url: str = ""
    adms_api_token: str = ""
    hunter_api_url: str = ""
    hunter_api_token: str = ""
    comercial_api_url: str = ""
    comercial_api_token: str = ""

    # Canal interno del lector de WhatsApp (HMAC)
    whatsapp_hmac_secret: str = "cambie-este-secreto-whatsapp"
    # Fuente de WhatsApp (siempre de solo lectura): web (lector de grupos), business (webhook de la API oficial
    # de WhatsApp Business) o ambos
    whatsapp_modo: str = "web"
    whatsapp_business_verify_token: str = ""  # el mismo que se escribe en la configuración del webhook en Meta
    whatsapp_business_app_secret: str = ""  # secreto de la aplicación de Meta: firma X-Hub-Signature-256
    whatsapp_business_numeros: str = ""  # phone_number_id aceptados, separados por coma (vacío = cualquiera)
    whatsapp_business_etiqueta: str = "WhatsApp Business"

    @property
    def whatsapp_lee_web(self) -> bool:
        return self.whatsapp_modo in ("web", "ambos")

    @property
    def whatsapp_lee_business(self) -> bool:
        return self.whatsapp_modo in ("business", "ambos")

    @property
    def whatsapp_business_numeros_set(self) -> set[str]:
        return {x.strip() for x in self.whatsapp_business_numeros.split(",") if x.strip()}

    @property
    def es_produccion(self) -> bool:
        return self.entorno == "produccion"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.es_produccion:
        if s.auth_mode != "oidc":
            raise RuntimeError("En producción solo se permite autenticación OIDC (Keycloak)")
        if "cambie" in s.secret_key or len(s.secret_key) < 32:
            raise RuntimeError("GT_SECRET_KEY no es segura para producción")
        if "cambie" in s.whatsapp_hmac_secret:
            raise RuntimeError("GT_WHATSAPP_HMAC_SECRET no es seguro para producción")
        if s.whatsapp_modo not in ("web", "business", "ambos"):
            raise RuntimeError("GT_WHATSAPP_MODO debe ser web, business o ambos")
        if s.whatsapp_lee_business and (len(s.whatsapp_business_verify_token) < 24
                                        or len(s.whatsapp_business_app_secret) < 16
                                        or not s.whatsapp_business_numeros_set):
            raise RuntimeError("WhatsApp Business: defina GT_WHATSAPP_BUSINESS_VERIFY_TOKEN (24+ caracteres), "
                               "GT_WHATSAPP_BUSINESS_APP_SECRET y GT_WHATSAPP_BUSINESS_NUMEROS")
        if s.storage_backend != "minio":
            raise RuntimeError("En producción los archivos deben ir a MinIO")
        if not s.clamav_host:
            raise RuntimeError("En producción se exige antivirus ClamAV para archivos")
    return s
