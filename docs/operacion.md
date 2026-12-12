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

Si cambia el puerto HTTPS (`GT_PUERTO_HTTPS`), incluya el puerto en `GT_URL_PUBLICA` (`https://servidor:8443`).

## Keycloak

1. Ingrese a `https://<dominio>/auth/admin` con `KC_ADMIN`.
2. En el realm `cnel`: *User federation → LDAP* para el Directorio Activo (solo lectura). Los usuarios de AD deben existir también en *Administración → Usuarios* del sistema, con el mismo nombre de usuario, para recibir roles y ámbito.
3. Deshabilite o elimine los usuarios de demostración.
4. El flujo `navegador-con-otp` exige TOTP a todos. Para WebAuthn (llaves de seguridad), agregue la ejecución correspondiente al subflujo.
5. Restrinja `/auth/admin` a la red interna (regla en Nginx o en el balanceador).

## Respaldos

- MariaDB: `docker compose exec mariadb mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" --single-transaction --routines --triggers gestion | gzip > respaldo.sql.gz` (incluye historial de versiones). Respalde también la base `keycloak`.
- MinIO: replicación de buckets (`mc mirror`) a un almacenamiento secundario.
- Pruebe la restauración periódicamente.

## Monitoreo

- Salud: `https://<dominio>/api/salud` y `docker compose ps` (cada servicio tiene chequeo de salud).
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
