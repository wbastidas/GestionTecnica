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
