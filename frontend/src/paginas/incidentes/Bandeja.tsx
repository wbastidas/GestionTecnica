// Bandeja única de incidentes (WhatsApp + formulario de guardias): lista priorizada, mapa y detalle en columnas flexibles.
import {
  Button, DynamicPage, DynamicPageTitle, FlexibleColumnLayout, Input, Label, List, ListItemStandard, MessageStrip, Option,
  SegmentedButton, SegmentedButtonItem, Select, Text, Timeline, TimelineItem, Title, Toolbar, ToolbarButton,
} from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Campo, Cargando, DialogoAccion, Estado, MensajeError, Prioridad, Rejilla, Seccion, useAviso } from '../../componentes/Comunes';
import Mapa from '../../componentes/Mapa';
import { post, qs } from '../../lib/api';
import { etiqueta, fechaHora, numero, PRIORIDADES } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const COLOR_PRIORIDAD: Record<number, string> = { 1: '#bb0000', 2: '#e76500', 3: '#0a6ed1', 4: '#6a6d70' };
const ACCION: Record<string, string> = {
  VALIDADO: 'Validar', ASIGNADO: 'Asignar cuadrilla', EN_CAMINO: 'En camino', EN_SITIO: 'En sitio', RESUELTO: 'Resuelto',
  CERRADO: 'Cerrar', DUPLICADO: 'Marcar duplicado', IMPROCEDENTE: 'Improcedente',
};
const DE_CUADRILLA = new Set(['EN_CAMINO', 'EN_SITIO', 'RESUELTO']);

// Nombres de los tipos de incidente (catálogo con vigencia); se cargan una vez.
let nombresTipo: Record<string, string> = {};
function useTipos() {
  const t = useDatos<any[]>('/incidentes/tipos');
  if (t.datos) nombresTipo = Object.fromEntries(t.datos.map((x) => [x.codigo, x.nombre]));
  return (c?: string | null) => (c ? nombresTipo[c] ?? etiqueta(c) : '');
}

function minutos(m?: number | null) {
  if (m === null || m === undefined) return '—';
  return m < 60 ? `${numero(m)} min` : `${numero(m / 60, 1)} h`;
}

function Detalle({ id, alCambio }: { id: string; alCambio: () => void }) {
  const nav = useNavigate();
  const aviso = useAviso();
  const { tiene } = useSesion();
  const { datos: i, error, recargar } = useDatos<any>(`/incidentes/${id}`);
  const tipo = useTipos();
  const cuadrillas = useDatos<any[]>(tiene('inc.gestionar') ? '/cuadrillas' : null);
  const [accion, setAccion] = useState<string | null>(null);
  const [extra, setExtra] = useState<any>({});
  const [contacto, setContacto] = useState<any>(null);
  const [ubicando, setUbicando] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  if (error) return <MensajeError error={error} />;
  if (!i) return <Cargando activo />;
  const permitidas = (i.transiciones as string[]).filter((t) => (DE_CUADRILLA.has(t) ? tiene('inc.cuadrilla', 'inc.gestionar') : tiene('inc.gestionar')));
  const hecho = () => { void recargar(); alCambio(); };
  return (
    <div style={{ padding: '1rem' }}>
      <Toolbar design="Transparent">
        <Title level="H4">{i.codigo} · {tipo(i.tipo)}</Title>
        {permitidas.map((t) => (
          <ToolbarButton key={t} text={ACCION[t] ?? etiqueta(t)} design={t === 'CERRADO' || t === 'ASIGNADO' ? 'Emphasized' : 'Default'}
            onClick={() => { setExtra({}); setAccion(t); }} />
        ))}
        {tiene('inc.gestionar') && i.estado !== 'CERRADO' && <ToolbarButton text="Prioridad" icon="high-priority" onClick={() => { setExtra({ prioridad: i.prioridad }); setAccion('PRIORIDAD'); }} />}
        <ToolbarButton icon="decline" design="Transparent" tooltip="Cerrar detalle" onClick={() => nav('/incidentes')} />
      </Toolbar>
      <MensajeError error={err} />
      {i.posible_falla_mayor && <MessageStrip design="Negative" hideCloseButton>Posible falla mayor: varios reportes en la misma zona{i.evento_adms ? ` y salida en ADMS (${i.evento_adms.descripcion ?? i.evento_adms.id_origen})` : ''}.</MessageStrip>}
      {i.recurrencia > 0 && <MessageStrip design="Critical" hideCloseButton>El transformador tiene {i.recurrencia} incidentes previos recientes (recurrencia).</MessageStrip>}
      <Seccion titulo="Datos">
        <Rejilla>
          <Campo etiqueta="Estado"><Estado valor={i.estado} /></Campo>
          <Campo etiqueta="Prioridad"><Prioridad valor={i.prioridad} />{i.prioridad !== i.prioridad_automatica ? ` (automática ${i.prioridad_automatica})` : ''}</Campo>
          <Campo etiqueta="Origen">{etiqueta(i.origen)} · {i.num_reportes} reporte(s)</Campo>
          <Campo etiqueta="Creado">{fechaHora(i.creado_en)}</Campo>
          <Campo etiqueta="Dirección">{i.direccion} {i.referencia ? `(${i.referencia})` : ''}</Campo>
          <Campo etiqueta="Ciudad">{i.ciudad}</Campo>
          <Campo etiqueta="Código único">{i.codigo_unico}</Campo>
          <Campo etiqueta="Reclamante">
            {contacto ? `${contacto.reclamante_nombre ?? ''} ${contacto.telefono ?? ''}` : i.telefono ?? '—'}
            {!contacto && i.telefono && tiene('datos_personales.ver') && (
              <Button design="Transparent" icon="show" tooltip="Ver teléfono (queda registrado)" onClick={async () => {
                try { setContacto(await post(`/incidentes/${i.id}/revelar-contacto`)); } catch (e) { setErr(e as Error); } }} />
            )}
          </Campo>
          <Campo etiqueta="Transformador">{i.transformador ? <Button design="Transparent" onClick={() => nav(`/transformadores/${i.transformador_id}`)}>{i.transformador}</Button> : '—'}</Campo>
          <Campo etiqueta="Cuadrilla">{i.cuadrilla ?? '—'}</Campo>
          <Campo etiqueta="Ubicación">{etiqueta(i.certeza_ubicacion)}</Campo>
          <Campo etiqueta="Grupo vulnerable">{i.vulnerable ? 'Sí' : 'No'}</Campo>
        </Rejilla>
        <Text style={{ display: 'block', marginTop: 8 }}>{i.descripcion}</Text>
        {(i.motivos_prioridad ?? []).length > 0 && <Text style={{ display: 'block', marginTop: 4, color: 'var(--sapContent_LabelColor)' }}>Motivos de prioridad: {i.motivos_prioridad.join('; ')}</Text>}
      </Seccion>
      <Seccion titulo="Ubicación" acciones={tiene('inc.gestionar', 'inc.cuadrilla') && <Button design={ubicando ? 'Emphasized' : 'Default'} icon="map" onClick={() => setUbicando(!ubicando)}>{ubicando ? 'Haga clic en el mapa…' : 'Corregir ubicación'}</Button>}>
        <Mapa alto={260} marcador={i.lat ? { lat: Number(i.lat), lon: Number(i.lon) } : null}
          alClicMapa={ubicando ? async (lat, lon) => {
            try { await post(`/incidentes/${i.id}/ubicar`, { lat, lon }); setUbicando(false); aviso('Ubicación registrada'); hecho(); }
            catch (e) { setErr(e as Error); }
          } : undefined} />
      </Seccion>
      <Seccion titulo="Tiempos de atención">
        <Rejilla min={140}>
          <Campo etiqueta="Hasta validar">{minutos(i.tiempos.validacion)}</Campo>
          <Campo etiqueta="Hasta asignar">{minutos(i.tiempos.asignacion)}</Campo>
          <Campo etiqueta="Traslado">{minutos(i.tiempos.traslado)}</Campo>
          <Campo etiqueta="Atención">{minutos(i.tiempos.atencion)}</Campo>
          <Campo etiqueta="Total">{minutos(i.tiempos.total_resolucion ?? i.minutos_abierto)}</Campo>
        </Rejilla>
      </Seccion>
      <Seccion titulo={`Mensajes recibidos (${i.mensajes.length})`}>
        <List>
          {i.mensajes.map((m: any) => (
            <ListItemStandard key={m.id} wrappingType="Normal" description={m.texto.replace(/\*/g, '')}
              additionalText={`${etiqueta(m.metodo)}${m.criterio ? ' · ' + etiqueta(m.criterio) : ''}`}>
              {fechaHora(m.fecha_hora)} · {m.origen === 'WHATSAPP' ? `WhatsApp ${m.grupo ?? ''}` : 'Formulario'} · {m.remitente}
            </ListItemStandard>
          ))}
        </List>
        {i.duplicados.length > 0 && <Text>Duplicados unidos: {i.duplicados.map((d: any) => d.codigo).join(', ')}</Text>}
      </Seccion>
      <Seccion titulo="Historial">
        <Timeline>
          {i.historial.map((h: any) => (
            <TimelineItem key={h.id} icon="history" titleText={`${etiqueta(h.estado_anterior) || 'Inicio'} → ${etiqueta(h.estado_nuevo)}`}
              subtitleText={`${fechaHora(h.fecha)} · ${h.usuario}`}>{h.comentario}</TimelineItem>
          ))}
        </Timeline>
      </Seccion>
      <DialogoAccion abierto={!!accion} titulo={accion === 'PRIORIDAD' ? 'Cambiar prioridad' : ACCION[accion ?? ''] ?? ''}
        comentario={accion === 'PRIORIDAD' ? 'Motivo' : 'Comentario'}
        obligatorio={['DUPLICADO', 'IMPROCEDENTE', 'PRIORIDAD', 'RESUELTO'].includes(accion ?? '')}
        diseno={accion === 'IMPROCEDENTE' ? 'Negative' : 'Emphasized'} alCerrar={() => setAccion(null)}
        alConfirmar={async (c) => {
          if (accion === 'PRIORIDAD') await post(`/incidentes/${i.id}/prioridad`, { prioridad: Number(extra.prioridad), motivo: c });
          else await post(`/incidentes/${i.id}/estado`, { estado: accion, comentario: c || undefined, ...extra });
          aviso('Registrado');
          hecho();
        }}>
        {accion === 'ASIGNADO' && (
          <div className="campo"><Label required>Cuadrilla</Label>
            <Select onChange={(e: any) => setExtra({ cuadrilla_id: Number(e.detail.selectedOption.value) })}>
              <Option value="">Seleccione…</Option>
              {(cuadrillas.datos ?? []).map((c) => <Option key={c.id} value={String(c.id)}>{c.codigo} — {c.integrantes.map((p: any) => p.nombres.split(' ')[0]).join(', ')}</Option>)}
            </Select></div>
        )}
        {accion === 'DUPLICADO' && (
          <div className="campo"><Label required>Duplicado del incidente (id)</Label>
            <Input type="Number" onInput={(e: any) => setExtra({ duplicado_de_id: Number(e.target.value) })} /></div>
        )}
        {accion === 'PRIORIDAD' && (
          <div className="campo"><Label required>Nueva prioridad</Label>
            <Select onChange={(e: any) => setExtra({ prioridad: e.detail.selectedOption.value })}>
              {[1, 2, 3, 4].map((p) => <Option key={p} value={String(p)} selected={Number(extra.prioridad) === p}>{PRIORIDADES[p].texto}</Option>)}
            </Select></div>
        )}
      </DialogoAccion>
    </div>
  );
}

export default function Bandeja() {
  const { id } = useParams();
  const nav = useNavigate();
  const { tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const [vista, setVista] = useState<'lista' | 'mapa'>('lista');
  const estado = sp.get('estado') ?? 'ABIERTOS';
  const ruta = '/incidentes' + qs({ estado, prioridad: sp.get('prioridad'), origen: sp.get('origen'), q: sp.get('q'), tam: 200 });
  const { datos, error, cargando, recargar } = useDatos<any>(ruta);
  const mapa = useDatos<any>(vista === 'mapa' && tiene('inc.ver') ? '/incidentes/mapa' : null);
  const fijar = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n); };
  const items: any[] = datos?.items ?? [];
  const tipo = useTipos();

  const lista = (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title wrappingType="None">Incidentes</Title>}
      subheading={<span>{datos?.total ?? 0} en la bandeja · ordenados por prioridad</span>}
      actionsBar={<Toolbar design="Transparent">
        {tiene('inc.ver') && <SegmentedButton onSelectionChange={(e: any) => setVista(e.detail.selectedItems[0].dataset.v)}>
          <SegmentedButtonItem data-v="lista" icon="list" selected={vista === 'lista'} tooltip="Lista" />
          <SegmentedButtonItem data-v="mapa" icon="map" selected={vista === 'mapa'} tooltip="Mapa" />
        </SegmentedButton>}
        <ToolbarButton icon="refresh" tooltip="Actualizar" onClick={() => void recargar()} />
        {tiene('inc.reportar') && <ToolbarButton icon="add" text="Nuevo" onClick={() => nav('/incidentes/nuevo')} />}
      </Toolbar>} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Estado</Label>
          <Select onChange={(e: any) => fijar('estado', e.detail.selectedOption.value)}>
            {['ABIERTOS', 'NUEVO', 'VALIDADO', 'ASIGNADO', 'EN_CAMINO', 'EN_SITIO', 'RESUELTO', 'CERRADO', 'DUPLICADO', 'IMPROCEDENTE'].map((s) => (
              <Option key={s} value={s} selected={estado === s}>{s === 'ABIERTOS' ? 'Abiertos' : etiqueta(s)}</Option>))}
          </Select></div>
        <div className="campo"><Label>Prioridad</Label>
          <Select onChange={(e: any) => fijar('prioridad', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option>
            {[1, 2, 3, 4].map((p) => <Option key={p} value={String(p)} selected={sp.get('prioridad') === String(p)}>{PRIORIDADES[p].texto}</Option>)}
          </Select></div>
        <div className="campo"><Label>Origen</Label>
          <Select onChange={(e: any) => fijar('origen', e.detail.selectedOption.value)}>
            <Option value="">Todos</Option>
            <Option value="WHATSAPP" selected={sp.get('origen') === 'WHATSAPP'}>WhatsApp</Option>
            <Option value="FORMULARIO" selected={sp.get('origen') === 'FORMULARIO'}>Formulario</Option>
          </Select></div>
        <div className="campo"><Label>Buscar</Label>
          <Input showClearIcon placeholder="Código, dirección, código único" value={sp.get('q') ?? ''} onChange={(e: any) => fijar('q', e.target.value)} /></div>
      </div>
      <MensajeError error={error} />
      {vista === 'mapa' && mapa.datos ? (
        <Mapa alto="62vh" calor={mapa.datos.calor}
          puntos={mapa.datos.abiertos.map((x: any) => ({ id: x.id, lat: x.lat, lon: x.lon, color: COLOR_PRIORIDAD[x.prioridad], radio: x.falla_mayor ? 10 : 6,
            titulo: `${x.codigo} · ${tipo(x.tipo)}`, detalle: `${etiqueta(x.estado)} · ${x.num_reportes} reporte(s) · ${etiqueta(x.certeza)}` }))}
          alClicPunto={(pid) => nav(`/incidentes/${pid}${window.location.search}`)} />
      ) : (
        <Cargando activo={cargando}>
          <List onItemClick={(e: any) => nav(`/incidentes/${e.detail.item.dataset.id}${window.location.search}`)}>
            {items.map((x) => (
              <ListItemStandard key={x.id} data-id={x.id} selected={String(x.id) === id} wrappingType="Normal"
                description={[x.direccion ?? 'Sin dirección', x.ciudad, x.cuadrilla].filter(Boolean).join(' · ')}
                additionalText={etiqueta(x.estado)} additionalTextState={PRIORIDADES[x.prioridad]?.diseno === 'Negative' ? 'Negative' : 'None'}
                icon={x.posible_falla_mayor ? 'alert' : x.origen === 'WHATSAPP' ? 'discussion' : 'form'}>
                {PRIORIDADES[x.prioridad]?.texto} · {x.codigo} · {tipo(x.tipo)}{x.num_reportes > 1 ? ` (${x.num_reportes})` : ''}
                {x.minutos_abierto !== null ? ` · ${minutos(x.minutos_abierto)}` : ''}
              </ListItemStandard>
            ))}
          </List>
        </Cargando>
      )}
    </DynamicPage>
  );
  return (
    <FlexibleColumnLayout style={{ height: '100%' }} layout={id ? 'TwoColumnsMidExpanded' : 'OneColumn'}
      startColumn={lista} midColumn={id ? <div style={{ height: "100%", overflow: "auto" }}><Detalle key={id} id={id} alCambio={() => void recargar()} /></div> : undefined} />
  );
}
