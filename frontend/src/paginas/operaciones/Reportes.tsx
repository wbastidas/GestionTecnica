// Worklist de reportes diarios (cuadrilla: los suyos; jefe: los de su ámbito).
import { Button, DynamicPage, DynamicPageTitle, Label, Option, Select, Title } from '@ui5/webcomponents-react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Estado, MensajeError, Tabla } from '../../componentes/Comunes';
import { qs } from '../../lib/api';
import { fecha, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export default function Reportes() {
  const nav = useNavigate();
  const { tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const { datos, error, cargando } = useDatos<any>('/reportes' + qs({ estado: sp.get('estado'), fecha: sp.get('fecha'), tam: 100 }));
  const fijar = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n); };
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Reportes diarios</Title>}
      actionsBar={tiene('reporte.registrar') ? <Button design="Emphasized" icon="add" onClick={() => nav('/reportes/nuevo')}>Nuevo reporte</Button> : undefined} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Estado</Label>
          <Select onChange={(e: any) => fijar('estado', e.detail.selectedOption.value)}>
            <Option value="">Todos</Option>
            {['BORRADOR', 'ENVIADO', 'REVISADO', 'APROBADO', 'DEVUELTO', 'ENVIADO,REVISADO'].map((s) =>
              <Option key={s} value={s} selected={sp.get('estado') === s}>{s === 'ENVIADO,REVISADO' ? 'Por aprobar' : s.toLowerCase()}</Option>)}
          </Select></div>
      </div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos?.items} filas={18} alClic={(r) => nav(`/reportes/${r.id}`)} columnas={[
        { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fecha(value) },
        { Header: 'Hoja', accessor: 'hoja_numero' },
        { Header: 'Cuadrilla', accessor: 'cuadrilla' },
        { Header: 'Actividades', accessor: 'num_actividades', hAlign: 'End' },
        { Header: 'Enviado', accessor: 'enviado_en', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
        { Header: 'Observación', accessor: 'observacion_revision', minWidth: 220 },
      ]} />
    </DynamicPage>
  );
}
