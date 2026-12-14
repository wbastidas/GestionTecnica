# Supuestos de esta versión y preguntas abiertas

## Decisiones tomadas mientras se responden las preguntas

| Tema | Decisión provisional | Dónde se ajusta |
| --- | --- | --- |
| Motor y proyección del SIG | Conector genérico Oracle/SQL Server; EPSG:32717 (UTM 17S) | `GT_SIG_DATABASE_URL`, `GT_SIG_EPSG_ORIGEN`, `GT_SIG_MAPEO_ARCHIVO` |
| Campos SIG cliente-transformador | `COD_TRANSFORMADOR` en la vista de clientes | Mapeo SIG (JSON) |
| Servicios de OT, comercial, ADMS y Hunter | Contratos REST provisionales | `docs/conectores.md` |
| Catálogo de estructuras | Catálogo de ejemplo; se reemplaza importando el Excel oficial | *Administración → Catálogos* |
| Régimen laboral para horas extras | Código del Trabajo: 50 % suplementarias, 100 % extraordinarias y fines de semana; límites de 4 h diarias y 12 h semanales | *Administración → Parámetros* |
| Umbrales (carga, riesgo, plazos de alarmas, prioridades) | Valores de los requerimientos | *Administración → Parámetros* (doble aprobación) |
| Mapa base | OpenStreetMap | `GT_MAPA_TESELAS_URL` |
| MinIO | Imagen comunitaria `pgsty/minio` | `MINIO_IMAGE` |
| Pérdidas máximas NTE INEN 2114/2115 | Tabla de referencia cargada al iniciar; **verificar con la edición vigente** de cada norma | *Administración → Catálogos → Pérdidas máximas* |
| Conservación de datos personales | 730 días después del cierre del incidente | parámetro `datos.conservacion_contacto_dias` |
| Contratación pública | Solo control de estado y avance documental, registro manual, sin conexión al Portal del SERCOP; catálogo de procedimientos según LOSNCP reformada (RO 140, 2025) y RGLOSNCP D.E. 193 | `app/services/contratacion_catalogo.py` |
| WhatsApp | Modo `web` por defecto; `business` y `ambos` disponibles, siempre de solo lectura; las fotos de Business se registran sin descargarse | `GT_WHATSAPP_MODO` |
| Hurto y siniestro | Los registra quien encuentra el hecho (cuadrilla, bodega) o el jefe; otra persona revisa el movimiento | permisos `trafo.campo`, `trafo.ingreso`, `trafo.aprobar_movimiento` o `trafo.excepcion` |

## Preguntas abiertas (sección 16 de los requerimientos)

- [ ] Motor de la geodatabase (Oracle o SQL Server), versión de ArcGIS y si las clases de transformadores están versionadas.
- [ ] Nombres de los campos del SIG que vinculan cliente con transformador, y la proyección usada.
- [ ] Servicios web del sistema de OT y del comercial, y su autenticación.
- [ ] Marca del ADMS/SCADA y si tiene un histórico consultable.
- [ ] Contrato y API de Hunter disponibles para CNEL.
- [ ] Grupos de WhatsApp a leer y aprobación jurídica del tratamiento de esos datos.
- [ ] Catálogo de estructuras de CNEL EP en formato digital.
- [ ] Cantidad de transformadores, clientes y usuarios de la UN Milagro (dimensionamiento).
- [ ] Régimen laboral aplicable a cada grupo para las horas extras.

## Preguntas surgidas en la implementación

- [ ] Plazo de conservación de teléfonos y nombres de reclamantes según la política documental de CNEL. El mensaje original de WhatsApp no se modifica nunca (requerimiento de trazabilidad), así que el plazo de borrado de esos datos choca con esa regla: ¿se conserva el mensaje completo, o se borra al vencer el plazo con una excepción aprobada por Jurídico?
- [ ] Valores oficiales de pérdidas máximas de NTE INEN 2114 y 2115 en su edición vigente.
- [ ] ¿CNEL usa HashiCorp Vault u otro gestor de secretos, y un SIEM (Wazuh) ya operativo al que enviar los registros?
- [ ] ¿Qué países se bloquean, si se activa el bloqueo, y si habrá un CDN delante del proxy?
- [ ] Contratación pública: ¿la lista de documentos por etapa coincide con los modelos de pliegos vigentes del SERCOP y con el procedimiento interno de CNEL? El catálogo se basa en la LOSNCP y su reglamento y debe validarlo el área jurídica; los modelos ajustados a las reformas de 2026 pueden haber cambiado documentos o nombres.
- [ ] Contratación pública: ¿qué unidades usan el módulo, quién tiene el rol CONTRATACION y se necesita la fase contractual (ejecución, recepción y liquidación) más adelante?
- [ ] WhatsApp Business: número y cuenta de Meta de CNEL, aprobación jurídica del tratamiento, si la cuenta permite leer grupos y si se deben descargar las fotos que envían los ciudadanos (requiere un token de acceso de Meta y salida a `graph.facebook.com`).

- [ ] Windows Server: versión, número de núcleos, memoria y tipo de disco (SSD) del servidor del piloto. La capacidad se midió en 4 vCPU; hay que repetir la prueba de carga en el servidor definitivo.
- [ ] SIG: ¿el listener de Oracle tiene configurado extproc (ST_SHAPELIB)? Sin extproc el sistema lee solo coordenadas de puntos, suficiente para postes, transformadores y clientes. También faltan los nombres reales de vistas y campos, si las clases están versionadas (vistas `_EVW`) y si las fechas de edición se guardan en UTC.
- [ ] Identidad: ¿se usa AD FS de Windows Server, Entra ID o Keycloak? ¿Qué valor de `amr` entrega el segundo factor?
- [ ] ¿Cuándo pasa el piloto a un servidor de base de datos (MariaDB, PostgreSQL o SQL Server) y quién lo administra?
- [ ] ¿A qué servidor o cinta se copia la carpeta `respaldos\` para que el respaldo no quede en el mismo disco?
