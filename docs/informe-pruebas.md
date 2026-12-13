# Informe de pruebas: fuerza bruta, pruebas inversas y funcionamiento

Fecha: 12-XII-2026. Entorno: pila completa de `docker compose` local (Nginx + ModSecurity CRS, API, Celery, MariaDB 11.4, Redis, MinIO, Keycloak y lector de WhatsApp simulado), en modo de desarrollo salvo donde se indica.

## Resumen

| Bloque | Pruebas | Resultado |
| --- | --- | --- |
| Pruebas automáticas (`backend/tests`) sobre SQLite | 82 | ✅ todas pasan |
| Las mismas 82 sobre MariaDB 11.4 real | 82 | ✅ todas pasan |
| Fuerza bruta sobre la pila real (Keycloak, sesiones, CSRF, enlaces firmados, límites de tasa, webhook) | 23 comprobaciones | ✅ |
| Prueba integral contra el sistema levantado (`infra/pruebas/prueba_integral.py`) | flujo completo | ✅ «TODO CORRECTO», cadena de auditoría íntegra |
| Recorridos de pantallas con navegador (todas las páginas y roles, funciones nuevas y contratación) | 3 recorridos | ✅ 0 fallos |
| Análisis estático: Ruff, Bandit y TypeScript | — | ✅ sin hallazgos |

Las pruebas inversas encontraron **4 defectos**, todos corregidos y cubiertos por pruebas (ver «Hallazgos»).

**Actualización del 13-XII-2026: instalación nativa en Windows con SQLite.** La pila se probó así: 4 instancias de la API, el programador nativo y Caddy con Coraza (OWASP CRS), sobre SQLite, en un equipo de 4 vCPU compartido con el generador de carga.

| Bloque | Pruebas | Resultado |
| --- | --- | --- |
| Pruebas automáticas (`backend/tests`), SQLite | 128 | ✅ todas pasan |
| Carga: 400 usuarios simultáneos con sesión propia (`infra/pruebas/carga.py`) | 3 ritmos | ✅ 0 errores hasta 163 peticiones/s; en saturación, 0,35 % de 503 «ocupado» y ningún 500 |
| Ataques masivos con los límites de producción (`infra/pruebas/ataques.py`) | 19 escenarios | ✅ 19/19 |
| Conector SIG contra Oracle XE 11.2 real con ST_GEOMETRY simulado (`infra/pruebas/sig_oracle11g.py`) | 9 comprobaciones | ✅ 9/9 |
| Copia SQLite → MariaDB 11.4 con `migrar_bd` | 71 tablas | ✅ sin diferencias, auditoría íntegra, pantallas funcionando sobre la base migrada |
| Respaldo en caliente durante la carga | 3 copias | ✅ menos de 1 s cada una, 0 errores en la API |
| Recorridos con navegador a través del WAF (todas las pantallas, 5 dispositivos, contratación, funciones de campo) | 5 recorridos | ✅ 0 fallos; el formulario guarda en la bandeja ante 503 y lo envía después |
| Ruff, Bandit (sin hallazgos de severidad media o alta sin justificar) y TypeScript | — | ✅ |

## 1. Fuerza bruta

### Inicio de sesión (Keycloak con doble factor)

Prueba con el usuario de demostración `sig2` desde el formulario real de Keycloak (flujo OIDC con PKCE):

| Comprobación | Resultado |
| --- | --- |
| Usuario inexistente y clave errada dan el **mismo** mensaje («Usuario o contraseña incorrectos.»): no se pueden adivinar usuarios | ✅ |
| Después de 5 intentos fallidos la **clave correcta deja de funcionar** (bloqueo temporal: 60 s que crecen hasta 15 min) | ✅ la API de administración informa `disabled: true` |
| Mientras dura el bloqueo, la página no revela que la cuenta está bloqueada | ✅ |
| Al desbloquear (administrador o vencimiento), la clave correcta vuelve a llegar al segundo factor (TOTP) | ✅ |
| El flujo de contraseña directa (`directAccessGrantsEnabled`) está apagado: no hay forma de probar claves sin el formulario | ✅ |

Configuración: `bruteForceProtected`, `failureFactor: 5`, `waitIncrementSeconds: 60`, `maxFailureWaitSeconds: 900` en `infra/keycloak/cnel-realm.json`. El usuario de prueba quedó desbloqueado al terminar.

### Sesiones, CSRF, enlaces firmados y límites de tasa

| Ataque | Resultado |
| --- | --- |
| 200 cookies de sesión aleatorias contra `/api/auth/yo` | Ninguna aceptada (401; el resto cortado con 429 por Nginx) |
| Ráfaga de 80 inicios de sesión | 79 × 429 (límite de Nginx para `/api/auth/`) |
| Ráfaga de 80 peticiones a Keycloak | 69 × 429 |
| Escritura sin token CSRF / con token CSRF inventado | 403 / 403 |
| Enlace firmado de un documento con la firma alterada | 403 (MinIO) |
| La misma firma sobre otro objeto | 403 |
| 100 firmas aleatorias sobre un enlace real | Ninguna aceptada |
| 400 peticiones seguidas de un mismo usuario autenticado | 76 atendidas, 324 × 429 (límite por usuario de la API) |

### Webhook de WhatsApp Business (a través de Nginx y el WAF)

| Ataque | Resultado |
| --- | --- |
| Verificación de suscripción con token incorrecto | 403 |
| Entrega con firma `X-Hub-Signature-256` falsa, vacía, de otro algoritmo, o con el cuerpo alterado | 401 |
| Ráfaga de 120 firmas falsas | Ninguna aceptada: 41 × 401 y 79 × 429 |
| Cuerpo de más de 1 MB | 413 (Nginx) |
| Métodos distintos de GET y POST | 403 |
| Reintento de una entrega legítima | No duplica el mensaje |
| Modo de WhatsApp sin `business` | El webhook responde 404, como si no existiera |

## 2. Pruebas inversas (negativas)

Archivo `backend/tests/test_inversas.py`; corre en la integración continua.

| Prueba | Qué hace |
| --- | --- |
| Inventario de rutas | Toda ruta usa la sesión o está en una lista de públicas revisada una por una (salud, configuración, inicio de sesión, enlaces firmados, canales firmados por HMAC o por Meta). Una ruta nueva sin protección hace fallar la prueba. |
| Sin sesión | Todas las rutas protegidas (más de 120), con todos sus métodos, responden 401. |
| Matriz de permisos | 15 usuarios, uno por rol, contra todas las rutas: sin el permiso que la ruta declara, **403**; con el permiso, nunca 500. Se usan identificadores inexistentes para no alterar datos, y además identificadores enormes. |
| Acceso entre zonas | El jefe de Naranjito no puede ver incidentes, transformadores ni reportes de Milagro (403/404), ni cambiar el estado de un incidente ajeno; el jefe de Milagro sí los ve. |
| Entradas maliciosas en listados | Cada parámetro de cada listado recibe inyección SQL, XSS, rutas de archivos, bytes nulos, Unicode invertido, textos de 5000 caracteres, `NaN`, infinito y plantillas: nunca 500. |
| Cuerpos maliciosos | HTML y SQL se guardan como texto (la interfaz los muestra escapados); números extremos y JSON roto dan 422. |
| Sesión inventada y CSRF | 401 y 403. |
| Contratación pública | Quien carga un documento no lo aprueba (403); documentos y archivos de otro proceso o de otra persona (404/422); campos de más (422); roles sin permiso (403). |
| WhatsApp Business | 150 estructuras JSON aleatorias y 10 cargas malformadas: nunca 500. El código no contiene llamadas de salida a Meta. |

## 3. Pruebas de funcionamiento

- **Automáticas** (`backend/tests`): cálculos (cargabilidad, riesgo, horas extras, pérdidas), flujos de todos los módulos, contratación pública (validación de procedimientos según la LOSNCP, flujo documental hasta la adjudicación, cierres, alertas, aviso de etapas vencidas) y WhatsApp Business.
- **Integral** contra la pila: TLS y cabeceras, WAF (inyección SQL y XSS bloqueadas), CSRF, fotos por URL firmada, ciclo de incidentes con segregación, reporte diario, horas extras, doble aprobación de parámetros, importación de catálogos e integridad de la auditoría.
- **Pantallas** (Chromium): recorrido de todas las páginas con cada rol; firma, mediciones, escaneo de poste, tema oscuro, guardas de ruta; y para contratación: alta con sugerencia de procedimiento, carga de documento, aprobación por otra persona, cronograma, tablero, guía de procedimientos, lectura del director y acceso negado a cuadrillas.
- **WhatsApp Business en la pila real**, en modo `ambos` y `business`: verificación de Meta, ingesta de un reporte que crea un incidente, lector de WhatsApp Web en reposo y tablero sin falsas alarmas.

## Hallazgos y correcciones

| # | Hallazgo | Gravedad | Corrección |
| --- | --- | --- | --- |
| 1 | `GET /api/transformadores/diagrama` respondía sin iniciar sesión. Solo devolvía el diagrama de estados, sin datos, pero contradecía la regla de que toda ruta exige sesión. | Baja | Exige el permiso `trafo.ver`. La prueba de inventario impide que se repita. |
| 2 | Un identificador enorme en la URL (`/api/.../99999999999999999999999`) producía un error 500 por desbordamiento. | Media (ruido en registros, posible denegación) | Respuesta controlada 422 «Valor numérico fuera de rango» para toda la API. |
| 3 | `/api/red/postes` con latitud sin longitud, o con `NaN`/infinito, producía un error 500. | Media | Validación de coordenadas y radio; 422 con mensaje claro. |
| 4 | El webhook de WhatsApp Business fallaba con 500 ante estructuras JSON inesperadas. Meta no las envía, pero un atacante con una firma robada sí podría. | Media | Lectura tolerante de la carga y descarte de marcas de tiempo absurdas; 150 casos de fuzzing en la integración continua. |

## Carga concurrente (Windows nativo, SQLite)

Cada usuario virtual hace lo de su perfil:

- **Jefe:** inicio, transformadores, cargabilidad, riesgo y bandeja.
- **Operador:** bandeja, tablero, detalle y notificaciones.
- **Guardia:** **escribe** reportes de incidentes y consulta los suyos.
- **Dirección:** inicio, riesgo y matriz.

Los 403 de la tabla son esperados: un jefe pidiendo transformadores de otra zona.

| Ritmo por usuario | Peticiones/s | p95 lecturas | p95 escritura | Errores |
| --- | --- | --- | --- | --- |
| ~5 s entre acciones (uso real intenso) | 83 | < 60 ms | 86 ms | 0 |
| ~2,5 s | 163 | < 250 ms | 232 ms | 0 |
| ~1 s (CPU saturada) | 166 | ~2 s | 16 s | 73 de 20 615 (0,35 %) con 503 «ocupado» + Retry-After; el formulario los reintenta solo |

Defectos encontrados por la carga y corregidos, con su prueba:

| # | Hallazgo | Gravedad | Corrección |
| --- | --- | --- | --- |
| 5 | Errores 500 «database is locked» en el almacén de sesiones: el contador de límites por usuario escribía en cada petición | Alta | Contador en memoria por proceso (salvo Redis); escrituras con `BEGIN IMMEDIATE` |
| 6 | **Cadena de auditoría bifurcada** con 400 inicios de sesión simultáneos: en SQLite `SELECT … FOR UPDATE` no bloquea y la sesión no hace autoflush, así que dos peticiones leían la misma huella anterior. Lo mismo podía repetir números de secuencia. | Alta (integridad) | `app/db.py` abre la transacción con `BEGIN IMMEDIATE` ante cualquier `FOR UPDATE` en SQLite. Prueba con 24 hilos; 7 786 registros concurrentes posteriores sin bifurcación. |
| 7 | Al agotarse la espera de escritura, el error del controlador salía como 500 en lugar de 503 | Media | `BEGIN IMMEDIATE` por SQLAlchemy, para que lo capture el manejador de 503 |
| 8 | El registro de incidentes interpretaba el texto y buscaba la ubicación con el bloqueo de escritura tomado | Media (rendimiento) | Lecturas antes del primer `flush()` |
| 9 | «Mis reportes» recorría toda la tabla de mensajes; la búsqueda de repetidos recorría todos los incidentes abiertos | Media (crece con el volumen) | Índices nuevos (migración 0004), `PRAGMA optimize` nocturno y prueba de planes de consulta |
| 10 | El tablero de incidentes cargaba todos los incidentes del período | Alta (rendimiento) | Solo columnas de tiempo y máximo 50 fallas mayores: de 100 a 163 peticiones/s, de 123 errores a 0 |
| 11 | El formulario de campo mostraba error ante 503 o 429 en lugar de guardar en la bandeja | Media (posible pérdida del reporte) | `esTransitorio()` en el frontend: sin señal, 503, 429, 502 y 504 van a la bandeja de salida |
| 12 | Respaldo de SQLite por tramos (podía no terminar con escrituras continuas) y conexiones sin cerrar (en Windows el archivo no se puede borrar) | Media | Copia en un solo paso y `closing()`; respaldo horario de la base para el RPO de 1 hora |

## Ataques masivos (límites de producción)

`infra/pruebas/ataques.py` contra Caddy con el WAF y los límites normales (60 inicios de sesión y 1 200 peticiones a la API por minuto y por IP):

| Escenario | Resultado |
| --- | --- |
| Fuerza bruta: 300 intentos de inicio de sesión en ráfaga | 60 llegan al servidor y 240 reciben 429 |
| Suplantar la IP con `X-Forwarded-For`, `X-Real-IP` o `Forwarded` | Ignorado: siguen bloqueadas (50/50) |
| Inundación de 5 000 peticiones concurrentes sin sesión | 1 200 × 401 y 3 800 × 429; ningún 5xx |
| `/healthz` durante la inundación | 200 en todas las comprobaciones |
| Inyección SQL (2), XSS (2), recorrido de rutas Linux y Windows, inyección de órdenes y de PowerShell, Log4Shell, XXE | 403 del WAF en los 10 casos |
| Cuerpo de 25 MB | Cortado por el proxy (límite de 20 MB) |
| `/api/internal/*` y `/metrics` desde fuera | 404 |
| 300 conexiones lentas (slowloris) abiertas | Un usuario normal sigue respondiendo en ~10 ms |

El caso XXE dio 401 en la primera corrida: el WAF dejaba pasar `application/xml`, aunque la API no interpreta XML. Ahora el WAF solo acepta JSON, multipart y formularios URL (regla 900220, en Caddy y en Nginx).

## Cómo repetir las pruebas

```bash
cd backend && pytest                                         # incluye las pruebas inversas
GT_PRUEBAS_DATABASE_URL='mysql+pymysql://…' pytest           # sobre MariaDB 11.4
python infra/pruebas/prueba_integral.py https://localhost    # contra el sistema levantado
python infra/pruebas/carga.py --usuarios 400 --pausa 5       # carga (usuarios de usuarios_carga.py, límites altos)
python infra/pruebas/ataques.py --base https://servidor-pruebas   # ataques masivos, límites normales
```

Las pruebas de fuerza bruta contra Keycloak bloquean temporalmente al usuario usado: hágalas con un usuario de prueba y desbloquéelo después (*Keycloak → Usuarios → Desbloquear*, o `kcadm.sh delete attack-detection/brute-force/users/<id> -r cnel`). Nunca las ejecute contra producción sin autorización.

## Fuera de alcance de este informe

- **Prueba de penetración externa** antes de publicar en Internet (sigue pendiente, sección 14 de los requerimientos).
- Navegadores Safari y Firefox y teléfonos reales.
- Pruebas de carga en el servidor definitivo de CNEL y con el volumen real de la UN Milagro: las cifras de arriba son de un equipo de 4 vCPU compartido con el generador de carga.
