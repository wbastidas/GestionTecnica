# Seguridad

Referencia: OWASP ASVS nivel 2 y Ley Orgánica de Protección de Datos Personales.

## Perímetro (Nginx + ModSecurity)

- TLS 1.2/1.3 únicamente; HTTP redirige a HTTPS; HSTS de un año.
- **WAF:** ModSecurity con OWASP Core Rule Set, nivel de paranoia 1 y modo bloqueo (umbral de anomalía 5). La prueba integral verifica que se bloqueen inyección SQL y XSS.
- Exclusiones mínimas y documentadas en `infra/nginx/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf`: los parámetros de redirección de OIDC (`redirect_uri`, `iss`), algunos textos libres y la importación de Excel. Antes de añadir otra, revise el registro de auditoría de ModSecurity (JSON en `docker compose logs nginx`) y excluya solo el parámetro y la ruta afectados.
- Límites de peticiones por IP: 20 por segundo en la API (ráfaga 60) y 5 por segundo en inicio de sesión. Límite de conexiones simultáneas por IP. La API además limita por usuario.
- El canal interno del lector de WhatsApp (`/api/internal/`) devuelve 404 desde Internet.
- MinIO solo se publica para `GET`/`HEAD` de URL firmadas, que vencen en 5 minutos. La carga de archivos siempre pasa por la API.

## Cabeceras

`Content-Security-Policy` sin `unsafe-eval` ni scripts en línea (solo `self`; mapas y MinIO explícitos), `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy` (solo geolocalización y cámara propias), `Cross-Origin-Opener-Policy`, `Cache-Control: no-store` en la API.

## Identidad y sesiones

- Keycloak con OIDC (flujo de código + PKCE). El flujo de inicio de sesión exige usuario, contraseña **y** código TOTP a todos los usuarios; en el primer ingreso obliga a configurar el TOTP.
- La API verifica el claim `amr` (segundo factor) y rechaza sesiones sin él (`GT_OIDC_EXIGIR_MFA=true`). Si el usuario acaba de enrolar su TOTP, se le pide un nuevo ingreso con el código.
- Política de contraseñas (12 caracteres, mayúscula, minúscula, dígito, historial) y bloqueo progresivo por fuerza bruta en Keycloak.
- Patrón BFF: los tokens quedan en el servidor. El navegador recibe una cookie de sesión `HttpOnly`, `Secure`, `SameSite=Strict`, con inactividad de 30 minutos, rotación y duración máxima de 12 horas.
- CSRF por doble envío: cookie `gt_csrf` + cabecera `X-CSRF-Token` en toda escritura.
- El modo de desarrollo (`GT_AUTH_MODE=dev`) está prohibido en producción: la API no arranca si `GT_ENTORNO=produccion` sin OIDC, con claves débiles, sin MinIO o sin antivirus.

## Datos personales

- Teléfonos y cédulas se muestran enmascarados (`09*****567`). Verlos completos requiere el permiso `datos_personales.ver` y queda en la auditoría (`DATO_PERSONAL_VER`).
- El remitente de mensajes de WhatsApp se muestra parcialmente.
- Los mensajes originales se guardan sin modificar (tabla de solo agregar) para trazabilidad.

## Archivos

- Tamaño máximo configurable (15 MB), verificación del tipo real del contenido, re-codificación de imágenes (elimina contenido incrustado), huella SHA-256 y antivirus ClamAV.
- Buckets de evidencia con bloqueo de objetos (WORM). Las fotos no se borran: se anulan con motivo.

## Auditoría

Toda acción relevante (inicio de sesión, cambios de estado, aprobaciones, vista de datos personales, descarga de archivos, cambios de parámetros y roles) se registra con usuario, IP, fecha y detalle. La base de datos impide modificar o borrar registros y la cadena de huellas permite detectar manipulaciones.

## Pendiente antes de publicar en Internet

- Certificado TLS emitido por una autoridad reconocida (variables `GT_TLS_CERT` y `GT_TLS_CLAVE`).
- Prueba de penetración externa y corrección de hallazgos.
- Restringir la consola de administración de Keycloak (`/auth/admin`) a la red interna.
- Federación de Keycloak con el Directorio Activo y desactivación de los usuarios de demostración.
- Copias de respaldo cifradas de MariaDB y MinIO, y prueba de restauración.
