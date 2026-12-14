// Solicitudes de horas extras: propias (confirmar) o del ámbito (aprobar).
import { Bar, Button, Dialog, DynamicPage, DynamicPageTitle, Input, Label, Option, Select, TextArea, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Estado, MensajeError, Tabla } from '../../componentes/Comunes';
import { post, qs } from '../../lib/api';
import { aLocalInput, deLocalInput, fecha, hora, numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export default function HorasExtras() {
  const nav = useNavigate();
  const { usuario, tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const propias = sp.get('propias') === 'true' || !tiene('he.ver', 'he.aprobar_jefe', 'he.aprobar_director');
  const { datos, error, cargando } = useDatos<any>('/horas-extras' + qs({ estado: sp.get('estado'), propias, tam: 100 }));
  const [abierto, setAbierto] = useState(false);
  const hoy = aLocalInput().slice(0, 10);
  const [f, setF] = useState({ inicio: `${hoy}T16:30`, fin: `${hoy}T19:30`, motivo: '' });
  const [err, setErr] = useState<Error | null>(null);
  const fijar = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n); };
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Horas extras</Title>}
      subheading={<span>La solicitud se arma con la evidencia (OT, reporte diario, GPS, ADMS, incidentes); usted solo confirma.</span>}
      actionsBar={usuario?.persona_id && tiene('he.solicitar') ? <Button design="Emphasized" icon="add" onClick={() => setAbierto(true)}>Generar solicitud</Button> : undefined} />}>
      <div className="barra-filtros">
        {tiene('he.ver', 'he.aprobar_jefe') && <div className="campo"><Label>Ver</Label>
          <Select onChange={(e: any) => fijar('propias', e.detail.selectedOption.value)}>
            <Option value="">De mi ámbito</Option><Option value="true" selected={sp.get('propias') === 'true'}>Solo las mías</Option></Select></div>}
        <div className="campo"><Label>Estado</Label>
          <Select onChange={(e: any) => fijar('estado', e.detail.selectedOption.value)}>
            <Option value="">Todos</Option>
            {['GENERADA', 'CONFIRMADA', 'APROBADA_JEFE', 'APROBADA', 'EXPORTADA', 'RECHAZADA'].map((s) => <Option key={s} value={s} selected={sp.get('estado') === s}>{s.replace('_', ' ').toLowerCase()}</Option>)}
          </Select></div>
      </div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos?.items} filas={18} alClic={(s) => nav(`/horas-extras/${s.id}`)} columnas={[
        { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fecha(value) },
        { Header: 'Persona', accessor: 'persona.nombres', minWidth: 180 },
        { Header: 'Horario', accessor: 'inicio', Cell: ({ row }) => `${hora(row.original.inicio)} – ${hora(row.original.fin)}` },
        { Header: 'Horas', accessor: 'horas_solicitadas', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
        { Header: '50 %', accessor: 'horas_recargo_50', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
        { Header: '100 %', accessor: 'horas_recargo_100', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
        { Header: 'Respaldo', accessor: 'porcentaje_respaldo', hAlign: 'End', Cell: ({ value }) => `${numero(value)} %` },
        { Header: 'Alertas', accessor: 'alertas', Cell: ({ value }) => (value ?? []).length ? <span style={{ color: 'var(--sapNegativeTextColor)' }}>⚠ {(value ?? []).length}</span> : '' },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
      ]} />
      <Dialog open={abierto} headerText="Generar solicitud de horas extras" onClose={() => setAbierto(false)} style={{ width: 'min(32rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<><Button design="Emphasized" onClick={async () => {
          setErr(null);
          try { const s = await post('/horas-extras', { inicio: deLocalInput(f.inicio), fin: deLocalInput(f.fin), motivo: f.motivo || undefined }); nav(`/horas-extras/${s.id}`); }
          catch (e) { setErr(e as Error); }
        }}>Buscar evidencia y generar</Button><Button design="Transparent" onClick={() => setAbierto(false)}>Cancelar</Button></>} />}>
        <div className="formulario">
          <div className="campo"><Label required>Desde</Label><Input value={f.inicio} onInput={(e: any) => setF({ ...f, inicio: e.target.value })} /></div>
          <div className="campo"><Label required>Hasta</Label><Input value={f.fin} onInput={(e: any) => setF({ ...f, fin: e.target.value })} /></div>
          <div className="campo ancho"><Label>Motivo</Label><TextArea value={f.motivo} onInput={(e: any) => setF({ ...f, motivo: e.target.value })} /></div>
        </div>
        <MensajeError error={err} />
      </Dialog>
    </DynamicPage>
  );
}
