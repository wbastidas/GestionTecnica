# Seguridad

Referencia: OWASP ASVS nivel 2 y Ley Orgánica de Protección de Datos Personales.

## Perímetro (Nginx + ModSecurity)

- Solo TLS 1.3 (`GT_TLS_PROTOCOLOS`; agregue `TLSv1.2` únicamente si un equipo antiguo lo exige). HTTP redirige a HTTPS; HSTS de un año.
- **WAF:** ModSecurity con OWASP Core Rule Set, nivel de paranoia 1 y modo bloqueo (umbral de anomalía 5). La prueba integral verifica que se bloqueen inyección SQL y XSS.
- Exclusiones mínimas y documentadas en `infra/nginx/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf`: los parámetros de redirección de OIDC (`redirect_uri`, `iss`), algunos textos libres y la importación de Excel. Antes de añadir otra, revise el registro de auditoría de ModSecurity (JSON en `docker compose logs nginx`) y excluya solo el parámetro y la ruta afectados.
- Límites de peticiones por IP: 20 por segundo en la API (ráfaga 60) y 5 por segundo en inicio de sesión. Límite de conexiones simultáneas por IP. La API además limita por usuario.
- Bloqueo de países opcional: rangos CIDR en `infra/nginx/paises-bloqueados.conf` (vacío por defecto) responden 403. Con un CDN o balanceador delante, configure `real_ip` para que Nginx vea la IP real del cliente.
- El canal interno del lector de WhatsApp (`/api/internal/`) devuelve 404 desde Internet. Las métricas (`/metrics`) responden 404 a toda petición que llegue por el proxy.
- El webhook de WhatsApp Business (`/api/whatsapp-business/webhook`) es la única ruta que se llama sin sesión desde Internet: solo GET y POST, máximo 1 MB, límite de tasa propio. La API exige la firma `X-Hub-Signature-256` (HMAC-SHA256 con el secreto de la aplicación de Meta) sobre el cuerpo exacto, acepta solo los números configurados y responde 404 si el modo no incluye `business`. Si activa el bloqueo de países, no bloquee los rangos de Meta.
- MinIO solo se publica para `GET`/`HEAD` de URL firmadas, que vencen en 5 minutos. La carga de archivos siempre pasa por la API.

## Cabeceras

`Content-Security-Policy` sin `unsafe-eval` ni scripts en línea (solo `self`; mapas y MinIO explícitos), `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy` (solo geolocalización y cámara propias), `Cross-Origin-Opener-Policy`, `Cache-Control: no-store` en la API.

## Identidad y sesiones

- Keycloak con OIDC (flujo de código + PKCE). El token de identidad se valida con PyJWT: firma RS256 con la clave publicada por Keycloak (JWKS, recargada si rota), emisor, audiencia, vencimiento, `nonce` y `at_hash`. El flujo de inicio de sesión exige usuario, contraseña **y** código TOTP a todos los usuarios; en el primer ingreso obliga a configurar el TOTP.
- La API verifica el claim `amr` (segundo factor) y rechaza sesiones sin él (`GT_OIDC_EXIGIR_MFA=true`). Si el usuario acaba de enrolar su TOTP, se le pide un nuevo ingreso con el código.
- Política de contraseñas (12 caracteres, mayúscula, minúscula, dígito, historial) y bloqueo progresivo por fuerza bruta en Keycloak.
- Patrón BFF: los tokens quedan en el servidor. El navegador recibe una cookie de sesión `HttpOnly`, `Secure`, `SameSite=Strict`, con inactividad de 30 minutos, rotación y duración máxima de 12 horas.
- CSRF por doble envío: cookie `gt_csrf` + cabecera `X-CSRF-Token` en toda escritura.
- La pantalla oculta lo que el rol no puede usar y muestra “Sin acceso” si se escribe la dirección; la API vuelve a verificar rol y ámbito en cada petición.
- El modo de desarrollo (`GT_AUTH_MODE=dev`) está prohibido en producción: la API no arranca si `GT_ENTORNO=produccion` sin OIDC, con claves débiles, sin MinIO o sin antivirus.

## Datos personales

- Teléfonos y cédulas se muestran enmascarados (`09*****567`). Verlos completos requiere el permiso `datos_personales.ver` y queda en la auditoría (`DATO_PERSONAL_VER`).
- El remitente de mensajes de WhatsApp se muestra parcialmente.
- Los mensajes originales se guardan sin modificar (tabla de solo agregar) para trazabilidad.
- Conservación: cada noche (03:30) se borran el teléfono y el nombre del reclamante de los incidentes cerrados hace más de `datos.conservacion_contacto_dias` días (730 por defecto) y queda en la auditoría (`DATOS_ANONIMIZAR`). El plazo debe fijarse con la política documental de CNEL.

## Archivos

- Tamaño máximo configurable (15 MB), verificación del tipo real del contenido, re-codificación de imágenes (elimina contenido incrustado), huella SHA-256 y antivirus ClamAV.
- Buckets de evidencia con bloqueo de objetos (WORM). Las fotos no se borran: se anulan con motivo.

## Cifrado en reposo y secretos

- **MariaDB:** `file_key_management` con claves AES-256 en `infra/mariadb/claves/claves.txt` (las crea `infra/generar-env.sh`, permisos 600, fuera de git). Se cifran todas las tablas (`innodb_encrypt_tables=FORCE`), el registro de rehacer, los binlogs y los archivos temporales.
- **MinIO:** cifrado del lado del servidor (SSE-S3) con la clave `MINIO_KMS_SECRET_KEY`; la API activa el cifrado por defecto en cada bucket al iniciar (`GT_MINIO_CIFRADO=true`) y en producción no arranca si no puede hacerlo.
- **Respaldos:** cifrados con AES-256 (`GT_RESPALDO_CLAVE`), ver `docs/operacion.md`.
- **Secretos:** además de `.env`, la API lee cada variable desde un archivo con su nombre en `GT_DIR_SECRETOS` (por defecto `/run/secrets`), el formato de los secretos de Docker/Podman y del agente de HashiCorp Vault. Para usarlo, quite la variable de `.env`. Guarde las claves de cifrado y de respaldos también fuera del servidor: sin ellas no se recuperan los datos.

## Auditoría

Toda acción relevante (inicio de sesión, cambios de estado, aprobaciones, vista de datos personales, descarga de archivos, cambios de parámetros y roles) se registra con usuario, IP, fecha y detalle. La base de datos impide modificar o borrar registros y la cadena de huellas permite detectar manipulaciones. Cada registro sale también como JSON por la salida estándar, para que un recolector (Loki, agente de Wazuh) lo envíe al SIEM.

## Desarrollo seguro (CI)

`.github/workflows/ci.yml` corre en cada cambio: Ruff, pruebas sobre SQLite y sobre MariaDB 11.4 real, Bandit, pip-audit, `npm audit`, Semgrep (Python, TypeScript, React, Dockerfile y secretos) y Trivy sobre las imágenes de la API y de la web y sobre la configuración. Las dependencias de autenticación se eligieron por esto: `python-jose` se reemplazó por PyJWT porque pip-audit reportaba vulnerabilidades sin corregir.

## Pruebas de seguridad

`backend/tests/test_inversas.py` (en la integración continua) verifica que toda ruta exija sesión salvo una lista revisada, que cada rol reciba 403 en lo que no le corresponde, que no se crucen zonas y que ninguna entrada maliciosa produzca un error 500. Las pruebas de fuerza bruta contra Keycloak, sesiones, CSRF, enlaces firmados, límites de tasa y el webhook, y sus resultados, están en `docs/informe-pruebas.md`.

## Pendiente antes de publicar en Internet

- Certificado TLS emitido por una autoridad reconocida (variables `GT_TLS_CERT` y `GT_TLS_CLAVE`).
- Prueba de penetración externa y corrección de hallazgos.
- Restringir la consola de administración de Keycloak (`/auth/admin`) a la red interna.
- Federación de Keycloak con el Directorio Activo y desactivación de los usuarios de demostración.
- Programar los respaldos (`infra/respaldo.sh`) y copiar el directorio de respaldos a otro medio y a otro sitio (3-2-1).
- Si CNEL usa HashiCorp Vault: un agente que escriba los secretos en `/run/secrets` y, para MariaDB, el complemento `hashicorp_key_management` en lugar del archivo de claves.
- Conectar la salida de registros a Wazuh y Loki.
