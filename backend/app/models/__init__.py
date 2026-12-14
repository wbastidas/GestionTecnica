"""Importa todos los modelos para que el metadata quede completo."""
from app.models.activos import (  # noqa: F401
    Archivo,
    EventoFoto,
    EventoTransformador,
    PruebaTaller,
    PuntoInstalacion,
    SolicitudBaja,
    Termografia,
    Transformador,
)
from app.models.analitica import (  # noqa: F401
    ConsumoClienteMensual,
    CurvaTipo,
    FactorRiesgo,
    IndiceRiesgo,
    MedicionCabeceraHoraria,
    MedicionTransformadorHoraria,
    ResultadoCargabilidad,
    TemperaturaHoraria,
)
from app.models.catalogos import (  # noqa: F401
    CatalogoActividad,
    CatalogoEstructura,
    CatalogoMaterial,
    CatalogoPerdidas,
    TipoIncidente,
)
from app.models.contratacion import ProcesoContratacion, ProcesoDocumento, ProcesoEtapa  # noqa: F401
from app.models.horas_extras import EventoAdms, EvidenciaHE, Feriado, RecorridoGps, SolicitudHE  # noqa: F401
from app.models.incidentes import (  # noqa: F401
    Asignacion,
    EstadoLectorWhatsapp,
    HistorialEstado,
    Incidente,
    IncidenteReporte,
    MensajeCrudo,
    MensajeProcesamiento,
)
from app.models.operaciones import (  # noqa: F401
    OT,
    AsignacionMaterial,
    Cuadrilla,
    InspeccionSeguridad,
    Persona,
    ReporteActividad,
    ReporteConfirmacion,
    ReporteDiario,
    ReporteMaterial,
)
from app.models.red import (  # noqa: F401
    Alimentador,
    Cliente,
    ClienteTransformador,
    EstructuraSig,
    Poste,
    SigTransformador,
    Subestacion,
    Zona,
)
from app.models.seguridad import (  # noqa: F401
    Ambito,
    Aprobacion,
    Auditoria,
    CambioConfiguracion,
    ConectorEjecucion,
    Notificacion,
    Parametro,
    Permiso,
    Rol,
    RolPermiso,
    Secuencia,
    Usuario,
    UsuarioRol,
)
from app.models.sincronizacion import (  # noqa: F401
    AlarmaHistorial,
    AlarmaSig,
    SolicitudSig,
    SyncDiferencia,
    SyncEjecucion,
)

# Tablas maestras con versionado por sistema de MariaDB (WITH SYSTEM VERSIONING)
TABLAS_VERSIONADAS = [
    "zona", "subestacion", "alimentador", "poste", "estructura_sig", "cliente", "cliente_transformador",
    "sig_transformador", "transformador", "punto_instalacion", "catalogo_estructura", "catalogo_material",
    "catalogo_actividad", "catalogo_perdidas", "tipo_incidente", "usuario", "usuario_rol", "ambito", "parametro", "persona",
    "cuadrilla", "rol_permiso", "proceso_contratacion", "proceso_etapa", "proceso_documento",
]
# Tablas de solo agregar (triggers que impiden UPDATE/DELETE)
TABLAS_SOLO_AGREGAR = ["auditoria", "evento_transformador", "mensaje_crudo", "aprobacion", "historial_estado",
                       "alarma_historial", "evento_foto"]
