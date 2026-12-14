// Informes de termografía con clasificación NETA automática.
import { Bar, Button, Dialog, DynamicPage, DynamicPageTitle, Input, Label, Option, Select, TextArea, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { api, get, post } from '../../lib/api';
import { aLocalInput, deLocalInput, fechaHora } from '../../lib/formato';
import { obtenerGps, useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const NETA: Record<number, string> = { 1: '1 — Posible deficiencia', 2: '2 — Probable deficiencia', 3: '3 — Deficiencia', 4: '4 — Deficiencia mayor (reparar de inmediato)' };

export default function Termografias() {
  const aviso = useAviso();
  const { tiene } = useSesion();
  const { datos, error, cargando, recargar } = useDatos<any[]>('/termografias');
  const [abierto, setAbierto] = useState(false);
  const [f, setF] = useState<any>({ serie: '', fecha: aLocalInput(), delta_t_c: '', temp_max_c: '', temp_referencia_c: '', comparacion: 'SIMILAR', hallazgos: '' });
  const [informe, setInforme] = useState<File | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const c = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const guardar = async () => {
    setErr(null);
    try {
      const t = await get(`/transformadores/serie/${encodeURIComponent(f.serie)}`);
      let informe_archivo_id: number | undefined;
      if (informe) {
        const fd = new FormData(); fd.append('archivo', informe); fd.append('bucket', 'informes-termografia');
        informe_archivo_id = (await api<{ id: number }>('/archivos', { formulario: fd })).id;
      }
      const gps = await obtenerGps().catch(() => undefined);
      const r = await post('/termografias', { transformador_id: t.id, punto_instalacion_id: t.punto_instalacion_id ?? undefined,
        fecha: deLocalInput(f.fecha), delta_t_c: Number(f.delta_t_c), temp_max_c: f.temp_max_c ? Number(f.temp_max_c) : undefined,
        temp_referencia_c: f.temp_referencia_c ? Number(f.temp_referencia_c) : undefined, comparacion: f.comparacion,
        hallazgos: f.hallazgos || undefined, informe_archivo_id, lat: gps?.lat, lon: gps?.lon });
      aviso(`Registrada. Clasificación NETA: ${NETA[r.clasificacion_neta]}`);
      setAbierto(false);
      void recargar();
    } catch (e) { setErr(e as Error); }
  };
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Termografías</Title>}
      actionsBar={tiene('termografia.registrar') ? <Button design="Emphasized" icon="add" onClick={() => setAbierto(true)}>Registrar</Button> : undefined} />}>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos} columnas={[
        { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Transformador', accessor: 'transformador_id' },
        { Header: 'ΔT (°C)', accessor: 'delta_t_c', hAlign: 'End' },
        { Header: 'Comparación', accessor: 'comparacion' },
        { Header: 'Clasificación NETA', accessor: 'clasificacion_neta', Cell: ({ value }) => NETA[value] ?? value },
        { Header: 'Hallazgos', accessor: 'hallazgos', minWidth: 240 },
      ]} />
      <Dialog open={abierto} headerText="Registrar termografía" onClose={() => setAbierto(false)} style={{ width: 'min(36rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<><Button design="Emphasized" disabled={!f.serie || !f.delta_t_c} onClick={guardar}>Guardar</Button><Button design="Transparent" onClick={() => setAbierto(false)}>Cancelar</Button></>} />}>
        <div className="formulario">
          <div className="campo"><Label required>Serie del transformador</Label><Input value={f.serie} onInput={c('serie')} /></div>
          <div className="campo"><Label required>Fecha</Label><Input value={f.fecha} onInput={c('fecha')} /></div>
          <div className="campo"><Label required>ΔT (°C)</Label><Input type="Number" value={f.delta_t_c} onInput={c('delta_t_c')} /></div>
          <div className="campo"><Label>Comparación</Label><Select onChange={(e: any) => setF({ ...f, comparacion: e.detail.selectedOption.value })}>
            <Option value="SIMILAR">Contra componente similar</Option><Option value="AMBIENTE">Contra temperatura ambiente</Option></Select></div>
          <div className="campo"><Label>Temperatura máxima (°C)</Label><Input type="Number" value={f.temp_max_c} onInput={c('temp_max_c')} /></div>
          <div className="campo"><Label>Temperatura de referencia (°C)</Label><Input type="Number" value={f.temp_referencia_c} onInput={c('temp_referencia_c')} /></div>
          <div className="campo ancho"><Label>Hallazgos</Label><TextArea value={f.hallazgos} onInput={c('hallazgos')} /></div>
          <div className="campo ancho"><Label>Informe (PDF o imagen térmica)</Label><input type="file" accept="application/pdf,image/*" onChange={(e) => setInforme(e.target.files?.[0] ?? null)} /></div>
        </div>
        <MensajeError error={err} />
      </Dialog>
    </DynamicPage>
  );
}
