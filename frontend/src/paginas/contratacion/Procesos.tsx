// Contratación pública: lista de procesos (fases preparatoria y precontractual) con avance documental.
import {
  Bar, Button, CheckBox, Dialog, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, Option, ProgressIndicator,
  Select, TextArea, Title,
} from '@ui5/webcomponents-react';
import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Estado, MensajeError, Tabla } from '../../componentes/Comunes';
import { get, post, qs } from '../../lib/api';
import { fecha, numero, uuid } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export const ESTADOS_PROCESO: Record<string, string> = {
  EN_PREPARACION: 'En preparación', EN_CURSO: 'En curso', ADJUDICADO: 'Adjudicado', DESIERTO: 'Desierto',
  CANCELADO: 'Cancelado', ARCHIVADO: 'Archivado',
};

export const dolares = (v?: number | string | null) =>
  v === null || v === undefined || v === '' ? '—' : `USD ${Number(v).toLocaleString('es-EC', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const VACIO = { objeto: '', tipo_objeto: 'BIEN', procedimiento: '', categoria_especial: '', cpc: '', presupuesto_referencial: '',
  unidad_requirente: '', responsable_id: '', codigo_portal: '', en_catalogo: false };

export default function Procesos() {
  const nav = useNavigate();
  const { tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const filtros = { estado: sp.get('estado') ?? 'ABIERTOS', procedimiento: sp.get('procedimiento'), anio: sp.get('anio'), q: sp.get('q'),
    mios: sp.get('mios') === 'true' || undefined, solo_vencidos: sp.get('vencidos') === 'true' || undefined, tam: 200 };
  const { datos, error, cargando } = useDatos<any>('/contratacion/procesos' + qs(filtros));
  const catalogo = useDatos<any>('/contratacion/catalogo');
  const gestiona = tiene('contratos.gestionar');
  const responsables = useDatos<any[]>(gestiona ? '/contratacion/responsables' : null);
  const [abierto, setAbierto] = useState(false);
  const [f, setF] = useState<any>({ ...VACIO, client_uuid: uuid() });
  const [sugeridos, setSugeridos] = useState<any[]>([]);
  const [err, setErr] = useState<Error | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const procs: any[] = catalogo.datos?.procedimientos ?? [];
  const elegido = procs.find((p) => p.codigo === f.procedimiento);
  const fijar = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n); };
  const c = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });

  // Sugerencia orientativa según el objeto y el monto
  useEffect(() => {
    if (!abierto) return;
    const t = setTimeout(() => {
      get<any[]>('/contratacion/sugerencia' + qs({ tipo_objeto: f.tipo_objeto, presupuesto: f.presupuesto_referencial || undefined, en_catalogo: f.en_catalogo }))
        .then(setSugeridos).catch(() => setSugeridos([]));
    }, 300);
    return () => clearTimeout(t);
  }, [abierto, f.tipo_objeto, f.presupuesto_referencial, f.en_catalogo]);

  const crear = async () => {
    setErr(null);
    setOcupado(true);
    try {
      const cuerpo: any = { client_uuid: f.client_uuid, objeto: f.objeto, tipo_objeto: f.tipo_objeto, procedimiento: f.procedimiento,
        unidad_requirente: f.unidad_requirente, cpc: f.cpc || undefined, codigo_portal: f.codigo_portal || undefined,
        presupuesto_referencial: f.presupuesto_referencial === '' ? undefined : Number(f.presupuesto_referencial),
        categoria_especial: f.categoria_especial ? Number(f.categoria_especial) : undefined,
        responsable_id: f.responsable_id ? Number(f.responsable_id) : undefined };
      const p = await post('/contratacion/procesos', cuerpo);
      setAbierto(false);
      setF({ ...VACIO, client_uuid: uuid() });
      nav(`/contratacion/${p.id}`);
    } catch (e) { setErr(e as Error); } finally { setOcupado(false); }
  };

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Contratación pública</Title>}
      subheading={<span>Estado y avance documental de cada proceso, desde la necesidad hasta la adjudicación. Registro manual; no se conecta al Portal del SERCOP.</span>}
      actionsBar={gestiona ? <Button design="Emphasized" icon="add" onClick={() => setAbierto(true)}>Nuevo proceso</Button> : undefined} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Buscar</Label>
          <Input placeholder="Objeto, código, CPC…" value={sp.get('q') ?? ''} onChange={(e: any) => fijar('q', e.target.value)} /></div>
        <div className="campo"><Label>Estado</Label>
          <Select onChange={(e: any) => fijar('estado', e.detail.selectedOption.value)}>
            <Option value="ABIERTOS" selected={filtros.estado === 'ABIERTOS'}>Abiertos</Option>
            <Option value="TODOS" selected={filtros.estado === 'TODOS'}>Todos</Option>
            {Object.entries(ESTADOS_PROCESO).map(([k, v]) => <Option key={k} value={k} selected={filtros.estado === k}>{v}</Option>)}
          </Select></div>
        <div className="campo"><Label>Procedimiento</Label>
          <Select onChange={(e: any) => fijar('procedimiento', e.detail.selectedOption.value)}>
            <Option value="">Todos</Option>
            {procs.map((p) => <Option key={p.codigo} value={p.codigo} selected={sp.get('procedimiento') === p.codigo}>{p.nombre}</Option>)}
          </Select></div>
        <div className="campo"><Label>Año</Label>
          <Input type="Number" style={{ width: '7rem' }} value={sp.get('anio') ?? ''} onChange={(e: any) => fijar('anio', e.target.value)} /></div>
        <div className="campo"><Label>Mostrar</Label>
          <CheckBox text="Solo con etapa vencida" checked={sp.get('vencidos') === 'true'} onChange={(e: any) => fijar('vencidos', e.target.checked ? 'true' : '')} /></div>
        {gestiona && <div className="campo"><Label>&nbsp;</Label>
          <CheckBox text="Solo los míos" checked={sp.get('mios') === 'true'} onChange={(e: any) => fijar('mios', e.target.checked ? 'true' : '')} /></div>}
      </div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos?.items} filas={20} alClic={(p) => nav(`/contratacion/${p.id}`)} sinDatos="No hay procesos con estos filtros"
        columnas={[
          { Header: 'Código', accessor: 'codigo', width: 130 },
          { Header: 'Objeto', accessor: 'objeto', minWidth: 260 },
          { Header: 'Procedimiento', accessor: 'procedimiento_nombre', minWidth: 170 },
          { Header: 'Presupuesto', accessor: 'presupuesto_referencial', hAlign: 'End', width: 150, Cell: ({ value }) => dolares(value) },
          { Header: 'Etapa actual', accessor: 'etapa_nombre', minWidth: 200, Cell: ({ row }) => {
            const p = row.original;
            if (!['EN_PREPARACION', 'EN_CURSO'].includes(p.estado)) return '—';
            return <span style={{ color: p.vencida ? 'var(--sapNegativeTextColor)' : undefined }}>
              {p.etapa_numero}/{p.etapas_total} · {p.etapa_nombre}{p.fecha_limite ? ` (límite ${fecha(p.fecha_limite)})` : ''}{p.vencida ? ' ⚠ vencida' : ''}
            </span>;
          } },
          { Header: 'Avance documental', accessor: 'avance', width: 170, Cell: ({ value }) =>
            <ProgressIndicator value={Number(value) || 0} displayValue={`${numero(value)} %`} valueState={value >= 100 ? 'Positive' : 'None'} style={{ width: '100%' }} /> },
          { Header: 'Por revisar', accessor: 'por_revisar', hAlign: 'End', width: 100, Cell: ({ row }) =>
            `${row.original.por_revisar}${row.original.observados ? ` · ${row.original.observados} obs.` : ''}` },
          { Header: 'Responsable', accessor: 'responsable', minWidth: 160 },
          { Header: 'Estado', accessor: 'estado', width: 140, Cell: ({ value }) => <Estado valor={value} texto={ESTADOS_PROCESO[value]} /> },
        ]} />

      <Dialog open={abierto} headerText="Nuevo proceso de contratación" onClose={() => setAbierto(false)} style={{ width: 'min(46rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<>
          <Button design="Emphasized" disabled={ocupado || !f.procedimiento} onClick={crear}>Crear proceso</Button>
          <Button design="Transparent" onClick={() => setAbierto(false)}>Cancelar</Button></>} />}>
        <div className="formulario">
          <div className="campo ancho"><Label required>Objeto de la contratación</Label>
            <TextArea rows={2} value={f.objeto} onInput={c('objeto')} placeholder="Descripción del bien, servicio, obra o consultoría" /></div>
          <div className="campo"><Label required>Tipo de objeto</Label>
            <Select onChange={(e: any) => setF({ ...f, tipo_objeto: e.detail.selectedOption.value })}>
              {Object.entries(catalogo.datos?.tipos_objeto ?? {}).map(([k, v]) => <Option key={k} value={k} selected={f.tipo_objeto === k}>{String(v)}</Option>)}
            </Select></div>
          <div className="campo"><Label>Presupuesto referencial (USD, sin IVA)</Label>
            <Input type="Number" value={f.presupuesto_referencial} onInput={c('presupuesto_referencial')} /></div>
          <div className="campo"><Label>Catálogo electrónico</Label>
            <CheckBox text="El bien o servicio está catalogado" checked={f.en_catalogo} onChange={(e: any) => setF({ ...f, en_catalogo: e.target.checked })} /></div>
          {sugeridos.length > 0 && (
            <div className="campo ancho">
              <MessageStrip design="Information" hideCloseButton>
                Corresponde (orientativo): {sugeridos.map((s, i) => <span key={s.codigo}>{i ? ' o ' : ''}
                  <a href="#" onClick={(e) => { e.preventDefault(); setF({ ...f, procedimiento: s.codigo }); }}>{s.nombre}</a></span>)}.
                Régimen especial y emergencia se eligen según la causal.
              </MessageStrip>
            </div>
          )}
          <div className="campo"><Label required>Procedimiento</Label>
            <Select onChange={(e: any) => setF({ ...f, procedimiento: e.detail.selectedOption.value })}>
              <Option value="" selected={!f.procedimiento}>Seleccione…</Option>
              {procs.filter((p) => p.objetos.includes(f.tipo_objeto)).map((p) =>
                <Option key={p.codigo} value={p.codigo} selected={f.procedimiento === p.codigo}>{p.nombre}</Option>)}
            </Select></div>
          {elegido?.requiere_categoria && (
            <div className="campo"><Label required>Categoría (LOSNCP 38)</Label>
              <Select onChange={(e: any) => setF({ ...f, categoria_especial: e.detail.selectedOption.value })}>
                <Option value="">Seleccione…</Option>
                {Object.entries(catalogo.datos?.categorias_especial ?? {}).map(([k, v]) =>
                  <Option key={k} value={k} selected={String(f.categoria_especial) === k}>{k}. {String(v)}</Option>)}
              </Select></div>
          )}
          <div className="campo"><Label>CPC</Label><Input value={f.cpc} onInput={c('cpc')} placeholder="Código CPC (9 dígitos)" /></div>
          <div className="campo"><Label required>Unidad requirente</Label><Input value={f.unidad_requirente} onInput={c('unidad_requirente')} /></div>
          <div className="campo"><Label>Código en el Portal</Label><Input value={f.codigo_portal} onInput={c('codigo_portal')} placeholder="Opcional" /></div>
          {(responsables.datos ?? []).length > 0 && (
            <div className="campo"><Label>Responsable</Label>
              <Select onChange={(e: any) => setF({ ...f, responsable_id: e.detail.selectedOption.value })}>
                <Option value="">Yo</Option>
                {(responsables.datos ?? []).map((u) => <Option key={u.id} value={String(u.id)} selected={String(f.responsable_id) === String(u.id)}>{u.nombre}</Option>)}
              </Select></div>
          )}
          {elegido && (
            <div className="campo ancho">
              <MessageStrip design="Information" hideCloseButton>
                <b>{elegido.nombre}</b> ({elegido.base_legal}): {elegido.etapas.length} etapas. {elegido.nota}
              </MessageStrip>
            </div>
          )}
        </div>
        <MensajeError error={err} />
      </Dialog>
    </DynamicPage>
  );
}
