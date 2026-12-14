import { BusyIndicator, IllustratedMessage } from '@ui5/webcomponents-react';
import '@ui5/webcomponents-fiori/dist/illustrations/UnableToLoad.js';
import { lazy, type ReactNode, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import Marco from './componentes/Marco';
import { useSesion } from './lib/sesion';
import Inicio from './paginas/Inicio';
import Login from './paginas/Login';

const p = (f: () => Promise<{ default: React.ComponentType<any> }>) => lazy(f);
const Transformadores = p(() => import('./paginas/transformadores/Lista'));
const Transformador = p(() => import('./paginas/transformadores/Detalle'));
const Ingreso = p(() => import('./paginas/transformadores/Ingreso'));
const Movimientos = p(() => import('./paginas/transformadores/Movimientos'));
const Bajas = p(() => import('./paginas/transformadores/Bajas'));
const Alarmas = p(() => import('./paginas/sig/Alarmas'));
const Solicitudes = p(() => import('./paginas/sig/Solicitudes'));
const Ejecuciones = p(() => import('./paginas/sig/Ejecuciones'));
const Cargabilidad = p(() => import('./paginas/analitica/Cargabilidad'));
const Riesgo = p(() => import('./paginas/analitica/Riesgo'));
const Termografias = p(() => import('./paginas/analitica/Termografias'));
const MisOT = p(() => import('./paginas/operaciones/MisOT'));
const Reportes = p(() => import('./paginas/operaciones/Reportes'));
const ReporteForm = p(() => import('./paginas/operaciones/ReporteForm'));
const ReporteDetalle = p(() => import('./paginas/operaciones/ReporteDetalle'));
const OTs = p(() => import('./paginas/operaciones/OTs'));
const Seguridad = p(() => import('./paginas/operaciones/Seguridad'));
const HorasExtras = p(() => import('./paginas/horas/HorasExtras'));
const HoraExtra = p(() => import('./paginas/horas/HoraExtra'));
const Exportar = p(() => import('./paginas/horas/Exportar'));
const Bandeja = p(() => import('./paginas/incidentes/Bandeja'));
const Tablero = p(() => import('./paginas/incidentes/Tablero'));
const NuevoIncidente = p(() => import('./paginas/incidentes/Nuevo'));
const Usuarios = p(() => import('./paginas/admin/Usuarios'));
const Parametros = p(() => import('./paginas/admin/Parametros'));
const Catalogos = p(() => import('./paginas/admin/Catalogos'));
const Conectores = p(() => import('./paginas/admin/Conectores'));
const Procesos = p(() => import('./paginas/contratacion/Procesos'));
const Proceso = p(() => import('./paginas/contratacion/Proceso'));
const TableroContratacion = p(() => import('./paginas/contratacion/Tablero'));
const CatalogoContratacion = p(() => import('./paginas/contratacion/Catalogo'));
const Auditoria = p(() => import('./paginas/admin/Auditoria'));

const HE = ['he.solicitar', 'he.ver', 'he.aprobar_jefe', 'he.aprobar_director', 'he.exportar'];
const CON = ['contratos.ver', 'contratos.gestionar', 'contratos.revisar'];

/** Guarda de ruta: los permisos coinciden con los del menú; la API vuelve a verificarlos en cada petición. */
function Con({ p: permisos, children }: { p: string[]; children: ReactNode }) {
  const { tiene } = useSesion();
  if (tiene(...permisos)) return <>{children}</>;
  return (
    <IllustratedMessage name="UnableToLoad" titleText="Sin acceso a esta sección"
      subtitleText="Su rol no tiene permiso para abrir esta página. Use el menú o pida el acceso a un administrador." />
  );
}

export default function App() {
  const { usuario, cargando } = useSesion();
  if (cargando) return <BusyIndicator active style={{ width: '100%', marginTop: '30vh' }} />;
  if (!usuario) return <Login />;
  return (
    <Marco>
      <Suspense fallback={<BusyIndicator active delay={200} style={{ width: '100%' }} />}>
        <Routes>
          <Route path="/" element={<Inicio />} />
          <Route path="/transformadores" element={<Con p={['trafo.ver']}><Transformadores /></Con>} />
          <Route path="/transformadores/ingreso" element={<Con p={['trafo.ingreso', 'trafo.recepcion']}><Ingreso /></Con>} />
          <Route path="/transformadores/movimientos" element={<Con p={['trafo.aprobar_movimiento']}><Movimientos /></Con>} />
          <Route path="/transformadores/bajas" element={<Con p={['trafo.solicitar_baja', 'trafo.baja_jefe', 'trafo.baja_director']}><Bajas /></Con>} />
          <Route path="/transformadores/:id" element={<Con p={['trafo.ver']}><Transformador /></Con>} />
          <Route path="/sig/alarmas" element={<Con p={['sig.ver']}><Alarmas /></Con>} />
          <Route path="/sig/alarmas/:id" element={<Con p={['sig.ver']}><Alarmas /></Con>} />
          <Route path="/sig/solicitudes" element={<Con p={['sig.ver']}><Solicitudes /></Con>} />
          <Route path="/sig/ejecuciones" element={<Con p={['sig.ver']}><Ejecuciones /></Con>} />
          <Route path="/cargabilidad" element={<Con p={['carga.ver']}><Cargabilidad /></Con>} />
          <Route path="/riesgo" element={<Con p={['riesgo.ver']}><Riesgo /></Con>} />
          <Route path="/termografias" element={<Con p={['riesgo.ver', 'termografia.registrar']}><Termografias /></Con>} />
          <Route path="/mis-ot" element={<Con p={['reporte.registrar']}><MisOT /></Con>} />
          <Route path="/reportes" element={<Con p={['reporte.ver', 'reporte.registrar']}><Reportes /></Con>} />
          <Route path="/reportes/nuevo" element={<Con p={['reporte.registrar']}><ReporteForm /></Con>} />
          <Route path="/reportes/:id/editar" element={<Con p={['reporte.registrar']}><ReporteForm /></Con>} />
          <Route path="/reportes/:id" element={<Con p={['reporte.ver', 'reporte.registrar']}><ReporteDetalle /></Con>} />
          <Route path="/ot" element={<Con p={['ot.ver']}><OTs /></Con>} />
          <Route path="/seguridad" element={<Con p={['seg.registrar', 'seg.aprobar']}><Seguridad /></Con>} />
          <Route path="/horas-extras" element={<Con p={[...HE]}><HorasExtras /></Con>} />
          <Route path="/horas-extras/exportar" element={<Con p={['he.exportar']}><Exportar /></Con>} />
          <Route path="/horas-extras/:id" element={<Con p={[...HE]}><HoraExtra /></Con>} />
          <Route path="/incidentes" element={<Con p={['inc.ver', 'inc.cuadrilla']}><Bandeja /></Con>} />
          <Route path="/incidentes/tablero" element={<Con p={['inc.ver']}><Tablero /></Con>} />
          <Route path="/incidentes/lector" element={<Con p={['inc.ver', 'admin.conectores']}><Tablero /></Con>} />
          <Route path="/incidentes/nuevo" element={<Con p={['inc.reportar']}><NuevoIncidente /></Con>} />
          <Route path="/incidentes/:id" element={<Con p={['inc.ver', 'inc.cuadrilla']}><Bandeja /></Con>} />
          <Route path="/contratacion" element={<Con p={[...CON]}><Procesos /></Con>} />
          <Route path="/contratacion/tablero" element={<Con p={[...CON]}><TableroContratacion /></Con>} />
          <Route path="/contratacion/catalogo" element={<Con p={[...CON]}><CatalogoContratacion /></Con>} />
          <Route path="/contratacion/:id" element={<Con p={[...CON]}><Proceso /></Con>} />
          <Route path="/admin/usuarios" element={<Con p={['admin.usuarios']}><Usuarios /></Con>} />
          <Route path="/admin/parametros" element={<Con p={['admin.parametros']}><Parametros /></Con>} />
          <Route path="/admin/catalogos" element={<Con p={['admin.catalogos']}><Catalogos /></Con>} />
          <Route path="/admin/conectores" element={<Con p={['admin.conectores']}><Conectores /></Con>} />
          <Route path="/admin/auditoria" element={<Con p={['auditoria.ver']}><Auditoria /></Con>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </Marco>
  );
}
