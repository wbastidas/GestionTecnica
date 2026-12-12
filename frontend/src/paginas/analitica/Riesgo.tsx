// Riesgo de falla = probabilidad × consecuencia (reglas explicables con pesos configurables).
import { Button, DynamicPage, DynamicPageTitle, Label, MessageStrip, Option, Select, Title } from '@ui5/webcomponents-react';
import { Fragment, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Estado, MensajeError, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import { post, qs } from '../../lib/api';
import { COLORES_BANDA, etiqueta, numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const NIVELES = [5, 4, 3, 2, 1];
function colorCelda(p: number, c: number) {
  const r = p * c;
  return r >= 16 ? COLORES_BANDA.CRITICO : r >= 10 ? COLORES_BANDA.ALTO : r >= 5 ? '#e9c400' : COLORES_BANDA.BAJO;
}

export default function Riesgo() {
  const nav = useNavigate();
  const aviso = useAviso();
  const { usuario, tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const f = { zona_id: sp.get('zona_id'), banda: sp.get('banda'), tam: 200 };
  const lista = useDatos<any>('/riesgo' + qs(f));
  const matriz = useDatos<any>('/riesgo/matriz' + qs({ zona_id: sp.get('zona_id') }));
  const tendencia = useDatos<any[]>('/riesgo/tendencia' + qs({ zona_id: sp.get('zona_id') }));
  const modelos = useDatos<any>('/riesgo/modelos');
  const [err, setErr] = useState<Error | null>(null);
  const fijar = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n); };
  const celda = (p: number, c: number) => matriz.datos?.celdas.find((x: any) => x.probabilidad === p && x.consecuencia === c)?.cantidad ?? 0;
  const periodos = [...new Set((tendencia.datos ?? []).map((x) => x.periodo))];

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Riesgo de falla</Title>} subheading={<span>Período {lista.datos?.periodo ?? '—'}</span>}
      actionsBar={tiene('riesgo.calcular') ? <Button icon="refresh" onClick={async () => {
        try { const r = await post('/riesgo/calcular', { periodo: lista.datos.periodo }); aviso(`Riesgo recalculado: ${r.subidas_de_banda} subieron de banda`); void lista.recargar(); void matriz.recargar(); }
        catch (e) { setErr(e as Error); }
      }}>Recalcular</Button> : undefined} />}>
      <MensajeError error={lista.error ?? err} />
      {modelos.datos && <MessageStrip hideCloseButton design={modelos.datos.ml_habilitable ? 'Positive' : 'Information'} style={{ marginBottom: '1rem' }}>
        {modelos.datos.mensaje} (meses con historia: {modelos.datos.meses_historia})</MessageStrip>}
      <div className="barra-filtros">
        <div className="campo"><Label>Zona</Label>
          <Select onChange={(e: any) => fijar('zona_id', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option>{usuario?.ambito.zonas.map((z) => <Option key={z.id} value={String(z.id)} selected={sp.get('zona_id') === String(z.id)}>{z.nombre}</Option>)}</Select></div>
        <div className="campo"><Label>Banda</Label>
          <Select onChange={(e: any) => fijar('banda', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option>{['CRITICO', 'ALTO', 'MEDIO', 'BAJO'].map((b) => <Option key={b} value={b} selected={sp.get('banda') === b}>{etiqueta(b)}</Option>)}</Select></div>
      </div>
      <div className="lado-a-lado">
        <Seccion titulo="Matriz de riesgo 5 × 5">
          <div className="matriz" role="table" aria-label="Matriz de riesgo">
            {NIVELES.map((p) => (
              <Fragment key={p}>
                <div style={{ fontWeight: 600 }}>P{p}</div>
                {[1, 2, 3, 4, 5].map((c) => (
                  <div key={`${p}-${c}`} style={{ background: colorCelda(p, c), color: '#fff', fontWeight: 700 }}>{celda(p, c) || ''}</div>
                ))}
              </Fragment>
            ))}
            <div />{[1, 2, 3, 4, 5].map((c) => <div key={'c' + c} style={{ fontWeight: 600 }}>C{c}</div>)}
          </div>
          <Label style={{ marginTop: 8, display: 'block' }}>P = probabilidad (edad, envejecimiento térmico, sobrecarga, fallas, termografía, reclamos, aceite) · C = consecuencia (clientes, sensibles, potencia)</Label>
        </Seccion>
        <Seccion titulo="Tendencia por banda">
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead><tr><th align="left">Período</th>{['BAJO', 'MEDIO', 'ALTO', 'CRITICO'].map((b) => <th key={b} align="right">{etiqueta(b)}</th>)}</tr></thead>
            <tbody>{periodos.map((p) => (
              <tr key={p} style={{ borderTop: '1px solid var(--sapList_BorderColor)' }}><td>{p}</td>
                {['BAJO', 'MEDIO', 'ALTO', 'CRITICO'].map((b) => <td key={b} align="right">{tendencia.datos!.find((x) => x.periodo === p && x.banda === b)?.cantidad ?? 0}</td>)}</tr>
            ))}</tbody>
          </table>
        </Seccion>
      </div>
      <Tabla cargando={lista.cargando} datos={lista.datos?.items} filas={15} alClic={(r) => nav(`/transformadores/${r.transformador_id}`)} columnas={[
        { Header: 'Serie', accessor: 'serie', minWidth: 130 },
        { Header: 'kVA', accessor: 'potencia_kva', hAlign: 'End', width: 70 },
        { Header: 'Año', accessor: 'anio_fabricacion', width: 70 },
        { Header: 'P', accessor: 'nivel_probabilidad', hAlign: 'Center', width: 50 },
        { Header: 'C', accessor: 'nivel_consecuencia', hAlign: 'Center', width: 50 },
        { Header: 'Riesgo', accessor: 'riesgo', hAlign: 'End', Cell: ({ value }) => numero(value, 1) },
        { Header: 'Banda', accessor: 'banda', Cell: ({ value, row }) => <span><Estado valor={value} />{row.original.subio_de_banda ? ' ▲' : ''}</span> },
        { Header: 'Explicación', accessor: 'explicacion', minWidth: 320 },
      ]} />
    </DynamicPage>
  );
}
