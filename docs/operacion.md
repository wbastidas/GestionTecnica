# Puesta en producción y operación

## Variables obligatorias en producción

| Variable | Valor |
| --- | --- |
| `GT_ENTORNO` | `produccion` |
| `GT_AUTH_MODE` | `oidc` (la API no arranca con `dev`) |
| `GT_CARGAR_DEMO` | `false` |
| `GT_SECRET_KEY`, `GT_WHATSAPP_HMAC_SECRET`, `GT_OIDC_CLIENT_SECRET` | aleatorios de 32 caracteres o más (`infra/generar-env.sh` los genera) |
| `GT_CLAMAV_HOST` | `clamav`, y arranque con `docker compose --profile antivirus up -d` |
| `GT_DOMINIO`, `GT_URL_PUBLICA` | dominio público, por ejemplo `gestion.cnel.gob.ec` y `https://gestion.cnel.gob.ec` |
| `GT_TLS_CERT`, `GT_TLS_CLAVE` | rutas del certificado dentro del contenedor nginx (monte `infra/certs/` en `/etc/nginx/certs`) |
| `GT_MAPA_TESELAS_URL`, `GT_TESELAS_ORIGEN` | servidor de teselas aprobado por CNEL |
| `GT_ADMIN_INICIAL` | usuario (el mismo de Keycloak/AD) que recibe el rol ADMIN si todavía no hay ningún administrador; no hace nada después |
| `MINIO_KMS_SECRET_KEY`, `GT_RESPALDO_CLAVE` | claves de cifrado de MinIO y de los respaldos (`infra/generar-env.sh`) |
| `GT_TLS_PROTOCOLOS` | `TLSv1.3` (por defecto) |
| `GT_WHATSAPP_MODO` | `web`, `business` o `ambos`. Con `business` o `ambos`, la API no arranca sin `GT_WHATSAPP_BUSINESS_VERIFY_TOKEN` (24+ caracteres), `GT_WHATSAPP_BUSINESS_APP_SECRET` y `GT_WHATSAPP_BUSINESS_NUMEROS` (ver `docs/lector-whatsapp.md`) |

`infra/generar-env.sh` crea `.env` con claves aleatorias y el archivo de claves de cifrado de MariaDB (`infra/mariadb/claves/claves.txt`). Si `.env` ya existe, solo agrega las variables nuevas de `.env.example`, sin tocar las que ya tienen valor. Al iniciar, la API aplica las migraciones y carga los catálogos base (roles, parámetros, pérdidas NTE INEN); los catálogos de ejemplo solo con `GT_CARGAR_DEMO=true`.

Si cambia el puerto HTTPS (`GT_PUERTO_HTTPS`), incluya el puerto en `GT_URL_PUBLICA` (`https://servidor:8443`).

## Keycloak

1. Ingrese a `https://<dominio>/auth/admin` con `KC_ADMIN`.
2. En el realm `cnel`: *User federation → LDAP* para el Directorio Activo (solo lectura). Los usuarios de AD deben existir también en *Administración → Usuarios* del sistema, con el mismo nombre de usuario, para recibir roles y ámbito.
3. Deshabilite o elimine los usuarios de demostración.
4. El flujo `navegador-con-otp` exige TOTP a todos. Para WebAuthn (llaves de seguridad), agregue la ejecución correspondiente al subflujo.
5. Restrinja `/auth/admin` a la red interna (regla en Nginx o en el balanceador).
6. Keycloak importa `infra/keycloak/cnel-realm.json` solo si el realm no existe. Los usuarios agregados después al archivo (por ejemplo `compras1` y `compras2`, de contratación pública) se crean a mano en un realm ya importado; en el sistema, `python -m app.seed.demo` agrega los usuarios de demostración que falten sin repetir el resto de la carga.

## Respaldos

`infra/respaldo.sh` cubre el RPO de 1 hora y el RTO de 4 horas de los requerimientos:

| Comando | Qué hace | Programación sugerida |
| --- | --- | --- |
| `infra/respaldo.sh completo` | Volcado de `gestion` y `keycloak` con la historia versionada (`--dump-history`), comprimido y cifrado, con su huella SHA-256 | diario 01:15 |
| `infra/respaldo.sh incremental` | Cierra el binlog actual y copia, cifrados, los binlogs nuevos | cada hora |
| `infra/respaldo.sh minio` | Réplica incremental de todos los buckets (`mc mirror`) | diario, después del completo |
| `infra/respaldo.sh probar` | Restaura el último volcado en un MariaDB temporal y cuenta tablas, transformadores, auditoría y tablas versionadas | mensual |
| `infra/respaldo.sh limpiar` | Borra respaldos de más de `GT_RESPALDO_DIAS` días (35) | diario |

Los respaldos quedan en `GT_RESPALDO_DIR` (por defecto `./respaldos`, fuera de git). Para cumplir 3-2-1, copie ese directorio a otro medio y a otro sitio. La réplica de MinIO guarda los objetos descifrados, así que el disco de destino debe estar cifrado.

**Recuperación:** restaure el último volcado (`openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:GT_RESPALDO_CLAVE < archivo | gunzip | mariadb ...`) y aplique en orden los binlogs posteriores con `mariadb-binlog archivo | mariadb ...` (la posición inicial está en la cabecera del volcado, `--master-data=2`). Se necesita el mismo `infra/mariadb/claves/claves.txt` si se restauran los archivos de datos.

## Monitoreo

- Salud: `https://<dominio>/api/salud` y `docker compose ps` (cada servicio tiene chequeo de salud).
- Prometheus y Grafana: `docker compose --profile monitoreo up -d` (requiere `GRAFANA_ADMIN_PASSWORD`). Ambos escuchan solo en 127.0.0.1 (puertos 9090 y 3000; use un túnel SSH). Grafana trae el tablero *Gestión Técnica — operación*: peticiones y errores de la API, percentil 95, conectores, lector de WhatsApp, alarmas SIG e incidentes abiertos. Las reglas de alerta están en `infra/monitoreo/alertas.yml` (API caída o lenta, conectores con falla o sin leer, verificación SIG atrasada, lector desconectado, alarmas vencidas); conecte Alertmanager para enviarlas por correo.
- La API expone `/metrics` solo dentro de la red de contenedores.
- Conectores: *Administración → Conectores* (fallas en 24 h).
- Lector de WhatsApp: tablero del centro de incidentes.
- WAF: `docker compose logs nginx` (registro de auditoría de ModSecurity en JSON).
- Integridad de la auditoría: *Administración → Auditoría → Verificar integridad*.

## Proxy corporativo con inspección TLS

Si la red de construcción usa un proxy que re-firma TLS, entregue el certificado raíz como secreto de construcción:

```bash
docker build --secret id=ca_corporativa,src=/ruta/ca-corporativa.crt -t gestion-tecnica/api:local backend
```

Los tres Dockerfile (API, Nginx/PWA y lector) aceptan este secreto opcional.

## Actualizaciones

```bash
git pull
docker compose build
docker compose up -d        # la API aplica las migraciones pendientes al iniciar
```
