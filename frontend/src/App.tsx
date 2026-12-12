import { BusyIndicator } from '@ui5/webcomponents-react';
import { lazy, Suspense } from 'react';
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
const Auditoria = p(() => import('./paginas/admin/Auditoria'));

export default function App() {
  const { usuario, cargando } = useSesion();
  if (cargando) return <BusyIndicator active style={{ width: '100%', marginTop: '30vh' }} />;
  if (!usuario) return <Login />;
  return (
    <Marco>
      <Suspense fallback={<BusyIndicator active delay={200} style={{ width: '100%' }} />}>
        <Routes>
          <Route path="/" element={<Inicio />} />
          <Route path="/transformadores" element={<Transformadores />} />
          <Route path="/transformadores/ingreso" element={<Ingreso />} />
          <Route path="/transformadores/movimientos" element={<Movimientos />} />
          <Route path="/transformadores/bajas" element={<Bajas />} />
          <Route path="/transformadores/:id" element={<Transformador />} />
          <Route path="/sig/alarmas" element={<Alarmas />} />
          <Route path="/sig/alarmas/:id" element={<Alarmas />} />
          <Route path="/sig/solicitudes" element={<Solicitudes />} />
          <Route path="/sig/ejecuciones" element={<Ejecuciones />} />
          <Route path="/cargabilidad" element={<Cargabilidad />} />
          <Route path="/riesgo" element={<Riesgo />} />
          <Route path="/termografias" element={<Termografias />} />
          <Route path="/mis-ot" element={<MisOT />} />
          <Route path="/reportes" element={<Reportes />} />
          <Route path="/reportes/nuevo" element={<ReporteForm />} />
          <Route path="/reportes/:id/editar" element={<ReporteForm />} />
          <Route path="/reportes/:id" element={<ReporteDetalle />} />
          <Route path="/ot" element={<OTs />} />
          <Route path="/seguridad" element={<Seguridad />} />
          <Route path="/horas-extras" element={<HorasExtras />} />
          <Route path="/horas-extras/exportar" element={<Exportar />} />
          <Route path="/horas-extras/:id" element={<HoraExtra />} />
          <Route path="/incidentes" element={<Bandeja />} />
          <Route path="/incidentes/tablero" element={<Tablero />} />
          <Route path="/incidentes/lector" element={<Tablero />} />
          <Route path="/incidentes/nuevo" element={<NuevoIncidente />} />
          <Route path="/incidentes/:id" element={<Bandeja />} />
          <Route path="/admin/usuarios" element={<Usuarios />} />
          <Route path="/admin/parametros" element={<Parametros />} />
          <Route path="/admin/catalogos" element={<Catalogos />} />
          <Route path="/admin/conectores" element={<Conectores />} />
          <Route path="/admin/auditoria" element={<Auditoria />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </Marco>
  );
}
