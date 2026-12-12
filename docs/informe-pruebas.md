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

## Cómo repetir las pruebas

```bash
cd backend && pytest                                         # incluye las pruebas inversas
GT_PRUEBAS_DATABASE_URL='mysql+pymysql://…' pytest           # sobre MariaDB 11.4
python infra/pruebas/prueba_integral.py https://localhost    # contra el sistema levantado
```

Las pruebas de fuerza bruta contra Keycloak bloquean temporalmente al usuario usado: hágalas con un usuario de prueba y desbloquéelo después (*Keycloak → Usuarios → Desbloquear*, o `kcadm.sh delete attack-detection/brute-force/users/<id> -r cnel`). Nunca las ejecute contra producción sin autorización.

## Fuera de alcance de este informe

- **Prueba de penetración externa** antes de publicar en Internet (sigue pendiente, sección 14 de los requerimientos).
- Navegadores Safari y Firefox y teléfonos reales.
- Pruebas de carga con el volumen real de la UN Milagro (pendiente del dimensionamiento).
