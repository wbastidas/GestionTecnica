"""Roles y permisos por defecto (sección 2 del documento de requerimientos)."""
from __future__ import annotations

PERMISOS: dict[str, str] = {
    # Módulo 1 - Trazabilidad
    "trafo.ver": "Consultar transformadores y su historia",
    "trafo.ingreso": "Registrar ingreso a bodega",
    "trafo.recepcion": "Aprobar la recepción en bodega",
    "trafo.reservar": "Reservar transformador para una OT",
    "trafo.campo": "Registrar instalación y retiro en campo",
    "trafo.aprobar_movimiento": "Revisar/aprobar movimientos de transformadores",
    "trafo.taller": "Registrar ingreso a taller, pruebas y resultados",
    "trafo.excepcion": "Registrar hurto o siniestro",
    "trafo.solicitar_baja": "Proponer la baja de un transformador",
    "trafo.baja_jefe": "Aprobar baja (jefatura)",
    "trafo.baja_director": "Aprobar baja (dirección)",
    "trafo.anular_evento": "Anular un evento con motivo (crea evento de anulación)",
    "trafo.editar_ficha": "Corregir datos técnicos de la ficha",
    # Módulo 1B
    "sig.ver": "Consultar alarmas y ejecuciones de sincronización SIG",
    "sig.sincronizar": "Ejecutar verificación SIG bajo demanda",
    "sig.gestionar": "Analizar y documentar alarmas SIG",
    "sig.cerrar": "Cerrar alarmas SIG",
    "sig.solicitudes": "Atender solicitudes de corrección del SIG",
    # Módulo 2 y 3
    "carga.ver": "Consultar cargabilidad",
    "carga.calcular": "Ejecutar cálculo de cargabilidad",
    "carga.datos": "Cargar consumos, curvas, temperaturas y mediciones",
    "riesgo.ver": "Consultar índice de riesgo",
    "riesgo.calcular": "Recalcular índice de riesgo",
    "termografia.registrar": "Registrar informes de termografía",
    # Módulo 4
    "ot.ver": "Consultar OT",
    "reporte.ver": "Consultar reportes diarios",
    "reporte.registrar": "Llenar el reporte diario",
    "reporte.aprobar": "Revisar y aprobar reportes diarios",
    # Módulo 5
    "he.solicitar": "Generar y confirmar sus horas extras",
    "he.ver": "Consultar horas extras del ámbito",
    "he.aprobar_jefe": "Aprobar horas extras del personal a cargo",
    "he.aprobar_director": "Aprobar horas extras sobre el umbral",
    "he.exportar": "Exportar horas extras aprobadas a Talento Humano",
    # Módulo 6
    "inc.reportar": "Reportar incidentes (formulario de guardias)",
    "inc.ver": "Consultar incidentes",
    "inc.gestionar": "Validar, asignar y cambiar estado de incidentes",
    "inc.cerrar": "Cerrar incidentes",
    "inc.cuadrilla": "Actualizar estado de incidentes asignados a su cuadrilla",
    # Seguridad industrial
    "seg.registrar": "Registrar inspecciones de seguridad",
    "seg.aprobar": "Aprobar informes de seguridad",
    # Contratación pública (fases preparatoria y precontractual)
    "contratos.ver": "Consultar procesos de contratación pública",
    "contratos.gestionar": "Crear procesos, cargar documentos, avanzar etapas y registrar el cierre",
    "contratos.revisar": "Revisar (aprobar u observar) documentos de contratación",
    # Transversal
    "datos_personales.ver": "Ver cédulas y teléfonos sin enmascarar (queda registrado)",
    "admin.usuarios": "Administrar usuarios, roles y ámbitos",
    "admin.catalogos": "Administrar catálogos",
    "admin.parametros": "Proponer y aprobar cambios de parámetros",
    "admin.conectores": "Ver y ejecutar conectores",
    "auditoria.ver": "Consultar auditoría completa",
}

_LECTURA_GENERAL = ["trafo.ver", "sig.ver", "carga.ver", "riesgo.ver", "ot.ver", "reporte.ver", "inc.ver", "he.ver",
                    "contratos.ver"]

ROLES: dict[str, dict] = {
    "ADMIN": {"nombre": "Administrador", "permisos": ["admin.usuarios", "admin.catalogos", "admin.parametros",
                                                      "admin.conectores", "trafo.ver", "sig.ver", "auditoria.ver"]},
    "DIRECTOR": {"nombre": "Director", "permisos": _LECTURA_GENERAL + [
        "he.aprobar_director", "trafo.baja_director", "riesgo.calcular", "carga.calcular", "sig.cerrar",
        "datos_personales.ver"]},
    "JEFE": {"nombre": "Jefe intermedio (zona, guardia, sección)", "permisos": _LECTURA_GENERAL + [
        "reporte.aprobar", "he.aprobar_jefe", "trafo.aprobar_movimiento", "trafo.baja_jefe", "trafo.reservar",
        "sig.gestionar", "sig.cerrar", "sig.sincronizar", "inc.gestionar", "inc.cerrar", "trafo.anular_evento",
        "datos_personales.ver", "he.solicitar", "trafo.recepcion"]},
    "OPERADOR": {"nombre": "Operador SCADA / Centro de Control", "permisos": [
        "trafo.ver", "inc.ver", "inc.gestionar", "inc.cerrar", "inc.reportar", "ot.ver", "he.solicitar",
        "datos_personales.ver", "sig.ver"]},
    "CUADRILLA": {"nombre": "Cuadrilla (jefe de guardia, linieros)", "permisos": [
        "trafo.ver", "trafo.campo", "reporte.registrar", "reporte.ver", "ot.ver", "he.solicitar", "inc.ver",
        "inc.cuadrilla", "inc.reportar"]},
    "BODEGUERO": {"nombre": "Bodeguero", "permisos": [
        "trafo.ver", "trafo.ingreso", "trafo.recepcion", "trafo.reservar", "he.solicitar"]},
    "TALLER": {"nombre": "Taller / mantenimiento", "permisos": [
        "trafo.ver", "trafo.taller", "trafo.solicitar_baja", "termografia.registrar", "riesgo.ver", "he.solicitar",
        "trafo.editar_ficha"]},
    "ANALISTA_SIG": {"nombre": "Analista SIG", "permisos": [
        "trafo.ver", "sig.ver", "sig.gestionar", "sig.cerrar", "sig.solicitudes", "sig.sincronizar"]},
    "COMERCIAL": {"nombre": "Comercial", "permisos": ["ot.ver", "he.solicitar", "inc.ver", "inc.reportar"]},
    "SEGURIDAD": {"nombre": "Seguridad industrial", "permisos": [
        "seg.registrar", "seg.aprobar", "ot.ver", "inc.ver", "he.solicitar"]},
    "GUARDIA": {"nombre": "Guardia (ALFA, unidades de vigilancia)", "permisos": ["inc.reportar"]},
    "AUDITOR": {"nombre": "Auditor", "permisos": _LECTURA_GENERAL + ["auditoria.ver", "admin.conectores"]},
    "PLANIFICACION": {"nombre": "Planificación", "permisos": [
        "trafo.ver", "carga.ver", "carga.calcular", "carga.datos", "riesgo.ver", "riesgo.calcular", "sig.ver"]},
    "TALENTO_HUMANO": {"nombre": "Talento Humano", "permisos": ["he.ver", "he.exportar"]},
    "CONTRATACION": {"nombre": "Contratación pública", "permisos": [
        "contratos.ver", "contratos.gestionar", "contratos.revisar", "he.solicitar"]},
}

# Permisos nuevos para roles que ya existen en instalaciones anteriores. Se otorgan una sola vez (queda marcado),
# así un administrador puede quitarlos después sin que vuelvan en el siguiente arranque.
ACTUALIZACIONES_ROLES: dict[str, dict[str, list[str]]] = {
    "2026-12-contratacion": {"DIRECTOR": ["contratos.ver"], "JEFE": ["contratos.ver"], "AUDITOR": ["contratos.ver"]},
}

# Vista inicial por rol (sección 2: "Cada rol tiene una vista inicial propia")
VISTA_INICIAL = {
    "CUADRILLA": "/mis-ot",
    "DIRECTOR": "/",
    "OPERADOR": "/incidentes",
    "GUARDIA": "/incidentes/nuevo",
    "BODEGUERO": "/transformadores",
    "TALLER": "/transformadores?estado=EN_TALLER",
    "ANALISTA_SIG": "/sig/alarmas",
    "TALENTO_HUMANO": "/horas-extras/exportar",
    "CONTRATACION": "/contratacion",
}
