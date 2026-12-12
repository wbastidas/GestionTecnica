// Seguridad industrial: inspecciones y acompañamientos con lista de verificación.
import { Bar, Button, CheckBox, Dialog, DynamicPage, DynamicPageTitle, Label, Option, Select, TextArea, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { Estado, MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { aLocalInput, deLocalInput, etiqueta, fechaHora } from '../../lib/formato';
import { obtenerGps, useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const LISTA = ['Equipo de protección personal completo', 'Permiso de trabajo y consignación', 'Verificación de ausencia de tensión',
  'Puesta a tierra temporal instalada', 'Señalización del área de trabajo', 'Escaleras y equipos de altura en buen estado',
  'Herramientas aisladas certificadas', 'Charla de seguridad de 5 minutos realizada'];

export default function Seguridad() {
  const aviso = useAviso();
  const { tiene } = useSesion();
  const { datos, error, cargando, recargar } = useDatos<any[]>('/seguridad/inspecciones');
  const personas = useDatos<any[]>('/personas');
  const [abierto, setAbierto] = useState(false);
  const [f, setF] = useState<any>({ tipo: 'INSPECCION', lista: {}, hallazgos: '', responsable: '' });
  const [err, setErr] = useState<Error | null>(null);
  const guardar = async () => {
    setErr(null);
    try {
      const g = await obtenerGps().catch(() => undefined);
      await post('/seguridad/inspecciones', { tipo: f.tipo, fecha_inicio: deLocalInput(aLocalInput()), lista_verificacion: Object.fromEntries(LISTA.map((x) => [x, !!f.lista[x]])),
        hallazgos: f.hallazgos || undefined, responsable_persona_id: Number(f.responsable), lat: g?.lat, lon: g?.lon });
      aviso('Inspección registrada');
      setAbierto(false);
      void recargar();
    } catch (e) { setErr(e as Error); }
  };
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Seguridad industrial</Title>}
      actionsBar={tiene('seg.registrar') ? <Button design="Emphasized" icon="add" onClick={() => setAbierto(true)}>Nueva inspección</Button> : undefined} />}>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos} columnas={[
        { Header: 'Fecha', accessor: 'fecha_inicio', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Tipo', accessor: 'tipo', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Cumplimiento', accessor: 'lista_verificacion', Cell: ({ value }) => { const v = Object.values(value ?? {}); return `${v.filter(Boolean).length}/${v.length}`; } },
        { Header: 'Hallazgos', accessor: 'hallazgos', minWidth: 260 },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} texto={etiqueta(value)} /> },
        { Header: '', accessor: 'id', width: 110, Cell: ({ row }) => row.original.estado === 'REGISTRADA' && tiene('seg.aprobar') ? (
          <Button onClick={async () => { try { await post(`/seguridad/inspecciones/${row.original.id}/aprobar`); void recargar(); } catch (e) { setErr(e as Error); } }}>Aprobar</Button>) : null },
      ]} />
      <MensajeError error={err} />
      <Dialog open={abierto} headerText="Nueva inspección de seguridad" onClose={() => setAbierto(false)} style={{ width: 'min(36rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<><Button design="Emphasized" disabled={!f.responsable} onClick={guardar}>Guardar</Button><Button design="Transparent" onClick={() => setAbierto(false)}>Cancelar</Button></>} />}>
        <div className="campo"><Label>Tipo</Label>
          <Select onChange={(e: any) => setF({ ...f, tipo: e.detail.selectedOption.value })}>
            {['INSPECCION', 'ACOMPANAMIENTO', 'INVESTIGACION'].map((t) => <Option key={t} value={t}>{etiqueta(t)}</Option>)}</Select></div>
        <div className="campo"><Label required>Responsable del trabajo inspeccionado</Label>
          <Select onChange={(e: any) => setF({ ...f, responsable: e.detail.selectedOption.value })}>
            <Option value="">— Seleccione —</Option>{(personas.datos ?? []).map((p) => <Option key={p.id} value={String(p.id)}>{p.nombres} · {p.cargo}</Option>)}</Select></div>
        <Label>Lista de verificación</Label>
        {LISTA.map((x) => <CheckBox key={x} text={x} checked={!!f.lista[x]} onChange={(e: any) => setF({ ...f, lista: { ...f.lista, [x]: e.target.checked } })} />)}
        <div className="campo"><Label>Hallazgos</Label><TextArea value={f.hallazgos} onInput={(e: any) => setF({ ...f, hallazgos: e.target.value })} /></div>
        <MensajeError error={err} />
      </Dialog>
    </DynamicPage>
  );
}
