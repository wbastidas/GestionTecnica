# Matriz de cumplimiento de los requerimientos

Recorrido punto por punto del documento *Requerimientos del Sistema de Gestión de Activos y Operaciones de Distribución (CNEL EP UN Milagro)*, con el estado de cada requisito en esta versión y dónde se implementa.

**Estados**

- ✅ **Cumple:** implementado y cubierto por pruebas automáticas o por la prueba integral.
- 🔌 **Listo para conectar:** implementado contra datos simulados, con la interfaz real preparada. Falta el dato o el acceso de CNEL (ver `docs/preguntas-abiertas.md`).
- 🟡 **Parcial:** implementado en parte, o depende de infraestructura fuera del sistema.
- ⏳ **Pendiente:** actividad de CNEL o previa a la publicación, no de código.

## 1. Alcance y objetivos

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Plataforma web única con backend en Python, MariaDB y MinIO | ✅ | `backend/`, `docker-compose.yml` |
| Seis módulos (1, 1B, 2, 3, 4, 5, 6) | ✅ | secciones 4 a 10 de esta matriz |
| No escribe en el SIG, sin facturación ni nómina, sin control SCADA | ✅ | Los conectores son de solo lectura; las horas extras se exportan a Talento Humano |

## 2. Roles, ámbito y segregación

| Requisito | Estado | Dónde |
| --- | --- | --- |
| 12 roles del documento (más Planificación y Talento Humano) | ✅ | `app/security/permisos.py` |
| Ámbito por unidad, zona, subestación o alimentador, filtrado en el servidor | ✅ | `app/security/deps.py`; prueba `test_permisos_por_rol` |
| Quien registra no aprueba (movimientos, bajas, horas extras, incidentes, parámetros, recepción) | ✅ | servicios de cada módulo; pruebas de flujos y prueba integral |
| Doble aprobación de cambios de configuración | ✅ | `app/api/admin.py`; prueba `test_parametro_con_doble_aprobacion` |
| Vista inicial por rol (cuadrilla: OT del día; director: indicadores; operador: bandeja y mapa) | ✅ | `VISTA_INICIAL` en `permisos.py`, `frontend/src/paginas/Inicio.tsx` |

## 3. Arquitectura y stack

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Solo el proxy expuesto; API, bases, conectores y lector en redes internas separadas | ✅ | Redes de `docker-compose.yml`: `interna`, `datos` y `lector` sin salida a Internet; el lector solo alcanza a la API y tiene su propia salida (`salida-lector`). Verificado: desde el lector no se llega a MariaDB, Redis, MinIO, Keycloak ni Nginx |
| UI5 Web Components for React, tema Horizon, PWA | ✅ | `frontend/` |
| MapLibre con OpenStreetMap | ✅ | `frontend/src/componentes/Mapa.tsx` (servidor de teselas configurable) |
| Nginx + ModSecurity (OWASP CRS) | ✅ | `infra/nginx/`; la prueba integral verifica el bloqueo de SQLi y XSS |
| Keycloak OIDC con doble factor | ✅ | `infra/keycloak/`, `app/security/oidc.py` |
| FastAPI, Pydantic, SQLAlchemy 2, Alembic | ✅ | `backend/` |
| Celery + Redis | ✅ | `app/tasks/` |
| MariaDB 11.4 con tipos espaciales y versionado por sistema | ✅ | `app/core/esquema_mariadb.py` |
| MinIO con versionado y bloqueo de objetos | ✅ | `app/core/archivos.py` |
| Lectura del SIG con SQLAlchemy y pyproj | 🔌 | `app/connectors/reales/sig_geodatabase.py` |
| Lector de WhatsApp con Playwright, sesión persistente, contenedor aislado | ✅ | `whatsapp-reader/` |
| Monitoreo con Prometheus y Grafana | ✅ | perfil `monitoreo`, `infra/monitoreo/` |
| Loki y Wazuh | 🟡 | La API escribe la auditoría y los registros como JSON en la salida estándar; falta instalar el recolector y conectar el SIEM de CNEL |
| Despliegue en contenedores | ✅ | `docker compose` |
| Cada conector registra cuándo leyó, cuántos registros trajo y si falló | ✅ | tabla `conector_ejecucion`, *Administración → Conectores*, métricas `gt_conector_*` |

## 4. Módulo 1: trazabilidad del transformador

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Equipo (serie) separado del punto de instalación, con historia de ambos | ✅ | modelos `Transformador`, `PuntoInstalacion`; ficha con línea de tiempo y puntos recorridos |
| Ocho estados y dos de excepción; solo las transiciones del diagrama | ✅ | `TRANSICIONES` en `app/services/transformadores.py` |
| Retirado pasa por taller antes de volver a disponible; baja solo desde taller, hurto o siniestro | ✅ | máquina de estados y `DialogoBaja` |
| Ficha: identificación, datos eléctricos, aceite, PCB, gases disueltos (IEEE C57.104) | ✅ | ficha técnica con historia “tal como estaba en” una fecha |
| Pérdidas del protocolo comparadas con NTE INEN 2114 y 2115 | ✅ | `comparar_perdidas`, catálogo `catalogo_perdidas`; prueba `test_perdidas_frente_a_nte_inen`. Los valores de la tabla deben verificarse con la edición vigente |
| Cada evento: fecha, OT, cuadrilla, estados, poste, estructura, alimentador, subestación, GPS, protecciones, mediciones por fase, puesta a tierra y materiales | ✅ | asistente de eventos en `Detalle.tsx`; materiales validados contra el catálogo vigente |
| Fotos con mínimo obligatorio por tipo, hora, GPS y SHA-256; anulación con motivo, nunca borrado | ✅ | `validar_fotos`, `app/core/archivos.py`, tabla `evento_foto` de solo agregar |
| Regla 1: un transformador en un solo punto y un punto con un transformador, salvo bancos | ✅ | `app/services/transformadores.py` |
| Regla 2: estructura compatible con potencia y fases según el catálogo | ✅ | ídem; catálogo importable desde Excel |
| Regla 3: baja con informe de taller, jefe, director y disposición del aceite | ✅ | flujo de bajas |
| Regla 4: eventos de solo agregar; la corrección anula y conserva ambos | ✅ | disparadores de MariaDB; evento `ANULACION` |
| Regla 5: línea de tiempo con fotos, OT, mediciones y alarmas | ✅ | pestaña *Línea de tiempo* de la ficha |
| Registro sin conexión desde el teléfono | ✅ | bandeja de salida (`frontend/src/lib/bandeja.ts`) |

## 5. Módulo 1B: sincronización con el SIG

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Usuario de solo lectura, solo las vistas necesarias, versión DEFAULT conciliada | 🔌 | conector real y su mapeo JSON (`docs/conectores.md`) |
| Geometrías a WKT y de UTM 17S a WGS84 | ✅ | `app/services/sig_sync.py` con pyproj |
| Lectura incremental por fecha de edición o por huella | ✅ | ídem |
| Carga inicial, verificación programada (02:00) y consulta bajo demanda con límite de frecuencia | ✅ | tareas Celery; `POST /api/sig/sincronizar` con intervalo mínimo |
| El resto del tiempo, copia local en MariaDB | ✅ | tablas de red |
| Siete tipos de discrepancia con lado y severidad del documento | ✅ | `TIPOS` en `sig_sync.py` |
| Flujo de alarma con responsable, plazo, evidencia de cierre y escalamiento (jefe, luego director) | ✅ | `cambiar_estado_alarma`, tarea de escalamiento cada hora |
| Bandeja de solicitudes al Área SIG en vez de escribir en el SIG | ✅ | *Sincronización SIG → Solicitudes* |
| Resumen de cada ejecución para auditoría | ✅ | `sync_ejecucion`, *Sincronización SIG → Ejecuciones* |

## 6. Módulo 2: cargabilidad

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Pasos 1 a 3: curvas típicas, calibración con la cabecera, factor de utilización | ✅ | `app/services/cargabilidad.py`; prueba `test_cargabilidad_y_riesgo` |
| Paso 4: punto caliente, envejecimiento y pérdida de vida (IEEE C57.91 / IEC 60076-7) con temperatura horaria | ✅ | `app/services/termico.py` |
| Marcar transformadores con k alto sostenido o reclamos de bajo voltaje para medición en campo | ✅ | resultado de cargabilidad |
| Transformadores con medición real fuera del reparto | ✅ | `tiene_medicion` |
| Curvas por temporada (seca y lluviosa) | ✅ | `curva_tipo` |
| Resultados: FU mensual y máximo, curva, horas sobre 100 %, pérdida de vida, confianza, sugerencias | ✅ | *Analítica → Cargabilidad* |
| Bandas configurables; la sobrecarga se confirma con la pérdida de vida | ✅ | parámetros `carga.*` |
| Fuentes reales: consumos comerciales, cabecera ADMS, temperatura | 🔌 | conectores comercial y ADMS |

## 7. Módulo 3: riesgo

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Riesgo = probabilidad × consecuencia, con reglas explicables y pesos configurables | ✅ | `app/services/riesgo.py`, parámetros `riesgo.*` |
| Diez factores del documento (edad, envejecimiento, sobrecarga, fallas, termografía NETA, reclamos, aceite, clientes, clientes sensibles, potencia) | ✅ | ídem |
| Matriz por zona y alimentador, lista priorizada, alerta al subir de banda, tendencia mensual | ✅ | *Analítica → Riesgo*; `banda_anterior` |
| Cada puntaje muestra los factores que lo explican | ✅ | detalle del índice |
| Modelos de aprendizaje automático | ⏳ | Previstos cuando haya de 12 a 24 meses de historia limpia, como dice el documento |

## 8. Módulo 4: reporte diario y OT

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Todos los campos del formato en papel (hoja correlativa, horarios, unidad, OT, actividades, dirección, trámite/INC, poste, coordenadas, materiales, integrantes) | ✅ | `ReporteForm.tsx`, `app/services/reporte_diario.py` |
| Dirección sugerida desde el SIG al elegir el poste | ✅ | al escribir, escanear o ubicar por GPS el poste |
| Lectura del código del poste con la cámara | ✅ | `componentes/Escaner.tsx` (ZXing) |
| Confirmación de cada integrante de la cuadrilla | ✅ | `reporte_diario.py` |
| Fotos por actividad y firma del jefe de guardia en pantalla | ✅ | `componentes/Firma.tsx`; firma validada (propia, imagen, bucket de documentos) e impresa en el PDF |
| Evento del módulo 1 creado desde la actividad de instalación, retiro o cambio | ✅ | prueba `test_ingreso_recepcion_y_cambio_por_reporte_diario` |
| Validaciones: poste existente, área de concesión, cantidades, materiales asignados por bodega | ✅ | `reporte_diario.py` |
| Flujo borrador → enviado → revisado → aprobado o devuelto | ✅ | ídem |
| PDF con el diseño del formato actual | ✅ | `GET /api/reportes/{id}/pdf` |
| Funciona sin señal | ✅ | bandeja de salida, firma incluida |
| OT desde el sistema propio de CNEL, con copia de cada OT leída | 🔌 | conector de OT |

## 9. Módulo 5: horas extras

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Solicitud armada a partir de la evidencia del día; el trabajador confirma | ✅ | `app/services/horas_extras.py`, tarea de las 23:40 |
| Evidencia por área: OT y reporte diario, Hunter, ADMS, comercial, termografía, seguridad industrial | ✅ / 🔌 | ídem; Hunter, ADMS y comercial con datos simulados |
| Resumen automático y porcentaje de horas respaldadas | ✅ | ídem |
| Alertas: poca evidencia, solapes, vehículo en base, límites del art. 55 | ✅ | ídem; límites configurables |
| Flujo con jefe, director sobre umbral y exportación a Talento Humano | ✅ | prueba `test_horas_extras_flujo` |
| Recargos del 50 % y 100 % como información | ✅ | ídem |

## 10. Módulo 6: centro de incidentes

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Formulario de guardias de una pantalla, también sin señal | ✅ | `paginas/incidentes/Nuevo.tsx` |
| Lector de WhatsApp: número dedicado, cada pocos minutos, guarda sin modificar, nunca envía | ✅ | `whatsapp-reader/`, tabla `mensaje_crudo` de solo agregar |
| Interpretación por plantilla y texto libre; nueve tipos; prioridad por riesgo y vulnerabilidad | ✅ | `app/services/interprete.py` |
| Alerta inmediata si WhatsApp se desconecta o pide QR | ✅ | latido y tarea de vigilancia |
| Prueba diaria del lector (riesgo de cambios en WhatsApp Web) | ✅ | aviso si está conectado y no entrega mensajes en 24 h |
| Ubicación por código único, por dirección o marcada en el mapa, con nivel de certeza | ✅ | `app/services/incidentes.py` |
| Agrupar repetidos por cliente, transformador o distancia y ventana de tiempo | ✅ | ídem, parámetros `inc.*` |
| Vincular con una salida activa del ADMS | ✅ | `_vincular_adms` |
| Reclamos recurrentes alimentan el riesgo | ✅ | factor de reclamos en `riesgo.py` |
| Estados y tiempo de cada tramo | ✅ | historial de estados de solo agregar |
| Tablero con mapa, capas, mapa de calor, filtros y contadores | ✅ | *Incidentes → Tablero* |
| WhatsApp Business (API oficial) como alternativa estable, seleccionable y de solo lectura | 🔌 | `GT_WHATSAPP_MODO`; webhook `/api/whatsapp-business/webhook` con firma de Meta. Falta la cuenta de Meta de CNEL |

## 11. Modelo de datos

| Requisito | Estado | Dónde |
| --- | --- | --- |
| POINT WGS84 con índice espacial | ✅ | `geom` mantenida por disparadores |
| Tablas maestras con `WITH SYSTEM VERSIONING` | ✅ | `TABLAS_VERSIONADAS` |
| Entidades de todos los grupos de la tabla | ✅ | `app/models/` |
| Buckets privados por dominio, nombres UUID, versionado, bloqueo de objetos y URL firmadas de pocos minutos | ✅ | `app/core/archivos.py` (5 minutos); la prueba integral verifica que una URL alterada se rechaza |

## 12. Seguridad

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Red: solo el proxy en la DMZ; el resto en redes internas | ✅ | `docker-compose.yml`; Nginx no alcanza MariaDB ni Redis |
| TLS 1.3, HSTS, WAF con OWASP CRS, límites por IP y por usuario | ✅ | `infra/nginx/`, `app/security/deps.py` |
| Bloqueo de países opcional | ✅ | `infra/nginx/paises-bloqueados.conf` (vacío por defecto) |
| Keycloak con TOTP obligatorio, bloqueo por intentos, expiración por inactividad | ✅ | realm `cnel`; prueba de inicio de sesión de extremo a extremo con OTP |
| WebAuthn y federación con el Directorio Activo | ⏳ | Configuración de Keycloak documentada en `docs/operacion.md` |
| Tokens de vida corta con rotación en cookies HttpOnly, Secure, SameSite; CSRF | ✅ | patrón BFF, `app/security/sesiones.py` |
| Rol y ámbito revisados en cada petición del servidor | ✅ | `requiere(...)` en cada ruta; la pantalla solo oculta |
| Pydantic estricto, consultas parametrizadas, CSP sin scripts externos | ✅ | `app/schemas/`, SQLAlchemy, cabeceras de Nginx |
| Archivos: tipo por contenido, tamaño, ClamAV, recodificación, fuera del servidor web | ✅ | `app/core/archivos.py`, perfil `antivirus` |
| SIG: solo lectura, credenciales fuera del código, ventanas y límites | ✅ / 🔌 | conector real y variables `GT_SIG_*` |
| Datos personales enmascarados, permiso para verlos y registro de quién los vio | ✅ | `datos_personales.ver`, evento `DATO_PERSONAL_VER` |
| Plazos de conservación definidos | 🟡 | Borrado automático del contacto de incidentes cerrados (730 días, configurable); falta la política documental de CNEL y decidir qué pasa con el mensaje original |
| Cifrado en reposo de MariaDB y MinIO | ✅ | `infra/mariadb/cifrado.cnf` (todas las tablas, redo, binlog y temporales); SSE-S3 en MinIO |
| Secretos en un gestor | 🟡 | La API lee los secretos desde archivos (Docker secrets o agente de Vault); falta el Vault de CNEL |
| Auditoría de solo agregar de accesos, cambios y exportaciones; envío a Wazuh | ✅ / 🟡 | cadena de huellas verificable; salida JSON lista para Wazuh |
| Bandit, Semgrep, pip-audit y Trivy en cada versión | ✅ | `.github/workflows/ci.yml` |
| Respaldos 3-2-1 con prueba de restauración mensual | ✅ / ⏳ | `infra/respaldo.sh` (completo, incremental horario, MinIO, prueba de restauración); la copia a otro medio y otro sitio la programa TI |
| WhatsApp aislado, sin acceso a las bases, canal interno autenticado | ✅ | redes `lector` y `salida-lector`, HMAC; prueba `test_lector_whatsapp_firmado` |
| OWASP ASVS 2 verificado por una prueba de penetración externa | ⏳ | Antes de publicar (fase 7) |

## 13. Experiencia de usuario (Fiori)

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Launchpad con mosaicos por rol | ✅ | `paginas/Inicio.tsx` |
| List Report + Object Page | ✅ | transformadores, OT, horas extras |
| Worklist | ✅ | alarmas SIG, bandeja de incidentes, movimientos por revisar |
| Analytical List Page | ✅ | cargabilidad y riesgo |
| Wizard para ingreso, instalación, retiro y baja | ✅ | `componentes/Asistente.tsx`, `Ingreso.tsx` |
| Flexible Column Layout para incidente con mapa | ✅ | `Bandeja.tsx`, `Alarmas.tsx` |
| Diseño adaptable y botones grandes en campo | ✅ | recorridos con vista de teléfono |
| PWA con cámara, GPS y trabajo sin conexión (reporte diario y eventos) | ✅ | ídem |
| Modo claro y oscuro, alto contraste, español de Ecuador y hora de Guayaquil | ✅ | `lib/tema.ts`, `lib/formato.ts` |

## 14. Requisitos no funcionales

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Disponibilidad 99,5 % y operación 24/7 | 🟡 | Chequeos de salud, reinicio automático y alertas; depende de la infraestructura del centro de datos |
| Listas y fichas en menos de 2 s (p95) | ✅ | Con 400 usuarios y 163 peticiones/s, p95 < 250 ms (4 vCPU, SQLite); métrica y alerta `ApiLenta` (ver `docs/informe-pruebas.md`) |
| 200 usuarios simultáneos | ✅ | Probado con 400 usuarios simultáneos, 0 errores hasta 163 peticiones/s; repetir en el servidor definitivo |
| Mensaje de WhatsApp en la bandeja en menos de 5 minutos | ✅ | lectura cada 2 minutos (`LECTOR_INTERVALO_SEG`) |
| RPO de 1 hora y RTO de 4 horas | ✅ | MariaDB: binlogs cifrados cada hora (`docs/operacion.md`). Windows con SQLite: respaldo verificado de la base cada hora y restauración en minutos (`docs/windows-server.md` §7 y §9). |
| Conservación: historia de activos sin vencimiento | ✅ | eventos de solo agregar y versionado |
| Navegadores y equipos | 🟡 | Probado con Chromium (escritorio y teléfono emulado); falta probar en Safari, Firefox y equipos reales |
| Métricas, registros y alertas de cada conector y tarea | ✅ | perfil `monitoreo` |
| API con OpenAPI y pruebas automáticas de cálculo y permisos | ✅ | `/api/docs`; `backend/tests/` (SQLite y MariaDB) |

## Ampliación: contratación pública (pedido posterior)

Control de los procesos en las fases preparatoria y precontractual hasta la adjudicación, con estado y avance documental. Registro manual, sin conexión al SERCOP.

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Todos los procedimientos vigentes en Ecuador: catálogo electrónico, ínfima cuantía, subasta inversa, licitación, concurso público de consultoría, feria inclusiva, precio fijo, régimen especial (9 categorías) y emergencia | ✅ | `app/services/contratacion_catalogo.py`; *Contratación pública → Procedimientos y requisitos* |
| Etapas y documentos habilitantes de cada procedimiento, según objeto y monto (comisión técnica desde USD 100 000) | ✅ | ídem |
| Estado del proceso y avance documental por etapa | ✅ | *Contratación pública → Procesos* y ficha del proceso |
| Validaciones legales básicas: procedimiento según objeto, tope de ínfima cuantía, categoría de régimen especial, procedimientos eliminados | ✅ | `app/services/contratacion.py`, `tests/test_contratacion.py` |
| Carga de documentos y revisión por otra persona; observaciones y «no aplica» para opcionales | ✅ | ídem |
| Cronograma por etapa, bloqueado después de las preguntas; avisos de vencimiento | ✅ | ídem; tarea diaria 07:10 |
| Adjudicación (sin reclamo en curso, todo aprobado, RUC y monto), desierto, cancelación (antes de las ofertas) y archivo | ✅ | ídem |
| Alertas: posible subdivisión de ínfimas, certificación presupuestaria posterior a la resolución de inicio, monto adjudicado mayor al presupuesto, umbral de USD 500 000 | ✅ | ídem |
| Validación del catálogo de documentos por el área jurídica de CNEL | ⏳ | `docs/preguntas-abiertas.md` |

## Ampliación: pruebas de fuerza bruta, inversas y de funcionamiento

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Fuerza bruta: bloqueo de Keycloak, sesiones, CSRF, enlaces firmados, límites de tasa, firmas del webhook | ✅ | `docs/informe-pruebas.md` |
| Pruebas inversas automáticas: rutas sin sesión, matriz de permisos por rol, acceso entre zonas, entradas maliciosas | ✅ | `backend/tests/test_inversas.py` (integración continua) |
| Pruebas de funcionamiento de todos los módulos (automáticas, integral y de pantallas) | ✅ | `backend/tests/`, `infra/pruebas/prueba_integral.py`, `docs/informe-pruebas.md` |
| Prueba de penetración externa | ⏳ | antes de publicar en Internet |

## Ampliación: Windows Server, SQLite, SIG en Oracle 11gR2, concurrencia y mantenibilidad

| Requisito | Estado | Dónde |
| --- | --- | --- |
| Instalación en Windows Server, sin Docker, con servicios, actualización sin corte y respaldos | ✅ | `infra/windows/`, `docs/windows-server.md` |
| Base SQLite al inicio, con cambio posterior a otro motor sin pérdida | ✅ | `docs/base-de-datos.md`, `app.herramientas.migrar_bd` (probado SQLite → MariaDB) |
| Lectura del SIG en ArcGIS sobre Oracle 11gR2 (ST_GEOMETRY) | ✅ | `docs/sig-oracle.md`; prueba contra Oracle 11.2 real (9/9) |
| Valores reales del SIG: vistas, campos, usuario de lectura y extproc | ⏳ | Área SIG de CNEL (`config\sig-mapeo.json`) |
| Muchos usuarios concurrentes | ✅ | 400 usuarios simultáneos sin errores hasta 163 peticiones/s; capacidad y límite de SQLite documentados |
| Protección ante ataques masivos (fuerza bruta, inundación, inyecciones, conexiones lentas) | ✅ | Caddy + Coraza CRS + límites por IP y por usuario; `infra/pruebas/ataques.py` (19/19) |
| Interfaz para todo tipo de dispositivo | ✅ | 170 pantallas probadas en 5 tamaños (teléfono, tablet, portátil y escritorio) sin desbordes; selectores de fecha táctiles |
| Documentación para mejoras futuras | ✅ | `docs/guia-desarrollo.md`, `docs/decisiones/` (ADR), comentarios en el código sobre cada decisión no obvia |

## 15 y 16. Fases, supuestos y preguntas abiertas

Las fases son el plan de puesta en marcha con CNEL. El código cubre todas, y cada fase queda sujeta a su condición de paso (validación del SIG, pilotos, aprobación jurídica, pruebas en paralelo y prueba de penetración). Las preguntas abiertas del documento, y las que surgieron durante la implementación, están en `docs/preguntas-abiertas.md`.
