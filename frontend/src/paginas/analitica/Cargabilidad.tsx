// Analytical List Page: cargabilidad mensual con gráfico por banda, mapa y lista priorizada.
import { Button, DynamicPage, DynamicPageHeader, DynamicPageTitle, Label, MessageStrip, Option, Select, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Barras, Estado, MensajeError, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import MapaRed from '../../componentes/MapaRed';
import { post, qs } from '../../lib/api';
import { COLORES_BANDA, etiqueta, numero, pct } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const BANDAS = ['SUBUTILIZADO', 'NORMAL', 'ALTO', 'SOBRECARGADO'];

export default function Cargabilidad() {
  const nav = useNavigate();
  const aviso = useAviso();
  const { usuario, tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const periodos = useDatos<string[]>('/cargabilidad/periodos');
  const f = { periodo: sp.get('periodo'), zona_id: sp.get('zona_id'), banda: sp.get('banda'), confianza: sp.get('confianza'),
              medicion: sp.get('medicion'), orden: sp.get('orden') ?? 'fu_max', tam: 200 };
  const { datos, error, cargando, recargar } = useDatos<any>('/cargabilidad' + qs(f));
  const [ocupado, setOcupado] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const fijar = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v); else n.delete(k);
    setSp(n);
  };
  const alims: Record<string, Record<string, number>> = {};
  for (const x of datos?.por_alimentador ?? []) (alims[x.alimentador] ??= {})[x.banda] = x.cantidad;

  const calcular = async () => {
    const p = datos?.periodo;
    if (!p) return;
    setOcupado(true); setErr(null);
    try { await post('/cargabilidad/calcular', { periodo: p, traer_datos: true }); aviso(`Cargabilidad ${p} recalculada`); void recargar(); }
    catch (e) { setErr(e as Error); } finally { setOcupado(false); }
  };

  return (
    <DynamicPage
      titleArea={<DynamicPageTitle heading={<Title>Cargabilidad de transformadores</Title>}
        subheading={<span>Período {datos?.periodo ?? '—'} · asignación de carga calibrada con la medición de cabecera</span>}
        actionsBar={tiene('carga.calcular') ? <Button icon="refresh" disabled={ocupado} onClick={calcular}>Recalcular período</Button> : undefined} />}
      headerArea={
        <DynamicPageHeader>
          <div className="barra-filtros">
            <div className="campo"><Label>Período</Label>
              <Select onChange={(e: any) => fijar('periodo', e.detail.selectedOption.value)}>
                {(periodos.datos ?? []).map((p) => <Option key={p} value={p} selected={p === datos?.periodo}>{p}</Option>)}</Select></div>
            <div className="campo"><Label>Zona</Label>
              <Select onChange={(e: any) => fijar('zona_id', e.detail.selectedOption.value)}>
                <Option value="">Todas</Option>{usuario?.ambito.zonas.map((z) => <Option key={z.id} value={String(z.id)} selected={sp.get('zona_id') === String(z.id)}>{z.nombre}</Option>)}</Select></div>
            <div className="campo"><Label>Banda</Label>
              <Select onChange={(e: any) => fijar('banda', e.detail.selectedOption.value)}>
                <Option value="">Todas</Option>{BANDAS.map((b) => <Option key={b} value={b} selected={sp.get('banda') === b}>{etiqueta(b)}</Option>)}</Select></div>
            <div className="campo"><Label>Confianza</Label>
              <Select onChange={(e: any) => fijar('confianza', e.detail.selectedOption.value)}>
                <Option value="">Todas</Option>{['MEDIDO', 'CALIBRADO', 'ESTIMADO'].map((b) => <Option key={b} value={b} selected={sp.get('confianza') === b}>{etiqueta(b)}</Option>)}</Select></div>
            <div className="campo"><Label>Medición en campo</Label>
              <Select onChange={(e: any) => fijar('medicion', e.detail.selectedOption.value)}>
                <Option value="">Todos</Option><Option value="true" selected={sp.get('medicion') === 'true'}>Solo los que requieren medición</Option></Select></div>
            <div className="campo"><Label>Ordenar por</Label>
              <Select onChange={(e: any) => fijar('orden', e.detail.selectedOption.value)}>
                <Option value="fu_max">Factor de utilización máximo</Option><Option value="perdida_vida" selected={sp.get('orden') === 'perdida_vida'}>Pérdida de vida</Option>
                <Option value="horas" selected={sp.get('orden') === 'horas'}>Horas sobre 100 %</Option></Select></div>
          </div>
        </DynamicPageHeader>
      }>
      <MensajeError error={error ?? err} />
      <MessageStrip hideCloseButton style={{ marginBottom: '1rem' }}>
        Bandas por factor de utilización máximo (kVA): &lt;30 % subutilizado · 30–80 % normal · 80–100 % alto · &gt;100 % sobrecargado.
        Una sobrecarga se confirma solo si el envejecimiento térmico (IEEE C57.91, temperatura ambiente real) supera el nominal.
      </MessageStrip>
      <div className="lado-a-lado">
        <Seccion titulo="Transformadores por banda">
          <Barras datos={BANDAS.map((b) => ({ etiqueta: etiqueta(b), clave: b, valor: datos?.por_banda?.[b] ?? 0 }))} colores={COLORES_BANDA} />
          <Label style={{ display: 'block', marginTop: '1rem' }}>Sobrecargados y altos por alimentador</Label>
          <Barras datos={Object.entries(alims).map(([a, b]) => ({ etiqueta: a, valor: (b.SOBRECARGADO ?? 0) + (b.ALTO ?? 0) }))
            .sort((x, y) => y.valor - x.valor).slice(0, 8)} alto={12} />
        </Seccion>
        <Seccion titulo="Mapa"><MapaRed alto={300} /></Seccion>
      </div>
      <Tabla cargando={cargando} datos={datos?.items} filas={15} alClic={(r) => nav(`/transformadores/${r.transformador_id}`)} columnas={[
        { Header: 'Serie', accessor: 'serie', minWidth: 130 },
        { Header: 'kVA', accessor: 'potencia_kva', hAlign: 'End', width: 70 },
        { Header: 'Clientes', accessor: 'num_clientes', hAlign: 'End', width: 80 },
        { Header: 'FU máx.', accessor: 'fu_max', hAlign: 'End', Cell: ({ value }) => pct(value) },
        { Header: 'Horas >100 %', accessor: 'horas_sobre_100', hAlign: 'End' },
        { Header: 'Envejec. equiv.', accessor: 'faa_equivalente', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
        { Header: 'Banda', accessor: 'banda', Cell: ({ value }) => <Estado valor={value} /> },
        { Header: 'Confianza', accessor: 'confianza', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Medir', accessor: 'requiere_medicion_campo', width: 70, Cell: ({ value, row }) => value ? <span title={row.original.motivo_medicion}>Sí</span> : '' },
        { Header: 'Sugerencia', accessor: 'sugerencia', minWidth: 260 },
      ]} />
    </DynamicPage>
  );
}
