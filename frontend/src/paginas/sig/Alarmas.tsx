// Worklist de alarmas SIG con columnas flexibles (lista + detalle).
import {
  Button, DynamicPage, DynamicPageTitle, FlexibleColumnLayout, Label, List, ListItemStandard, MessageStrip, Option,
  Select, Text, Timeline, TimelineItem, Title, Toolbar, ToolbarButton,
} from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Campo, DialogoAccion, Estado, MensajeError, Rejilla, Seccion, useAviso, Cargando } from '../../componentes/Comunes';
import { api, post, qs } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const TEXTO_ESTADO: Record<string, string> = {
  EN_ANALISIS: 'Tomar en análisis', CORREGIDA_SISTEMA: 'Corregida en el sistema', CORREGIDA_SIG: 'Corregida en el SIG',
  JUSTIFICADA: 'Justificar', CERRADA: 'Cerrar',
};

function DetalleAlarma({ id, alCambio }: { id: string; alCambio: () => void }) {
  const nav = useNavigate();
  const aviso = useAviso();
  const { tiene } = useSesion();
  const { datos: a, error, recargar } = useDatos<any>(`/sig/alarmas/${id}`);
  const [accion, setAccion] = useState<string | null>(null);
  const [archivo, setArchivo] = useState<File | null>(null);
  if (error) return <MensajeError error={error} />;
  if (!a) return <Cargando activo />;
  return (
    <div style={{ padding: '1rem' }}>
      <Toolbar design="Transparent">
        <Title level="H4">{a.titulo}</Title>
        {a.transiciones.filter((t: string) => (t === 'CERRADA' ? tiene('sig.cerrar') : tiene('sig.gestionar'))).map((t: string) => (
          <ToolbarButton key={t} text={TEXTO_ESTADO[t] ?? etiqueta(t)} design={t === 'CERRADA' ? 'Emphasized' : 'Default'} onClick={() => setAccion(t)} />
        ))}
        <ToolbarButton icon="decline" design="Transparent" tooltip="Cerrar detalle" onClick={() => nav('/sig/alarmas')} />
      </Toolbar>
      {a.vencida && <MessageStrip design="Negative" hideCloseButton>Plazo vencido — nivel de escalamiento {a.nivel_escalamiento}</MessageStrip>}
      <Seccion titulo="Datos de la alarma">
        <Rejilla>
          <Campo etiqueta="Estado"><Estado valor={a.estado} /></Campo>
          <Campo etiqueta="Severidad"><Estado valor={a.severidad === 'BAJA' ? 'BAJA_SEV' : a.severidad} texto={etiqueta(a.severidad)} /></Campo>
          <Campo etiqueta="Quién corrige">{a.lado === 'SIG' ? 'Área SIG' : a.lado === 'SISTEMA' ? 'Operación (sistema)' : 'Ambos'}</Campo>
          <Campo etiqueta="Código SIG">{a.codigo_sig}</Campo>
          <Campo etiqueta="Responsable">{a.responsable}</Campo>
          <Campo etiqueta="Plazo">{fechaHora(a.plazo)}</Campo>
          <Campo etiqueta="Creada">{fechaHora(a.creada_en)}</Campo>
          {a.transformador && <Campo etiqueta="Transformador"><Button design="Transparent" onClick={() => nav(`/transformadores/${a.transformador.id}`)}>{a.transformador.serie}</Button></Campo>}
        </Rejilla>
        <Text style={{ marginTop: 8, display: 'block' }}>{a.descripcion}</Text>
      </Seccion>
      {a.detalle && (
        <Seccion titulo={a.tipo === 'DATOS_DISTINTOS' ? 'Diferencia detectada (sistema → SIG)' : 'Detalle'}>
          <Rejilla>
            {Object.entries(a.detalle).map(([k, v]: [string, any]) => (
              <Campo key={k} etiqueta={etiqueta(k)}>
                {a.tipo === 'DATOS_DISTINTOS' && Array.isArray(v) ? `${v[0] ?? '—'} → ${v[1] ?? '—'}`
                  : Array.isArray(v) ? v.join(', ') : typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v)}
              </Campo>
            ))}
          </Rejilla>
        </Seccion>
      )}
      {a.solicitudes_sig.length > 0 && (
        <Seccion titulo="Solicitudes al Área SIG">
          <List>{a.solicitudes_sig.map((s: any) => (
            <ListItemStandard key={s.id} description={s.descripcion} additionalText={etiqueta(s.estado)}>{etiqueta(s.accion)}</ListItemStandard>))}</List>
        </Seccion>
      )}
      <Seccion titulo="Historial">
        <Timeline>
          {a.historial.map((h: any) => (
            <TimelineItem key={h.id} titleText={`${etiqueta(h.estado_anterior)} → ${etiqueta(h.estado_nuevo)}`} subtitleText={`${fechaHora(h.fecha)} · ${h.usuario}`} icon="history">
              {h.comentario}
            </TimelineItem>
          ))}
        </Timeline>
      </Seccion>
      <DialogoAccion abierto={!!accion} titulo={TEXTO_ESTADO[accion ?? ''] ?? ''} comentario="Comentario / resolución"
        obligatorio={accion !== 'EN_ANALISIS'} alCerrar={() => setAccion(null)}
        texto={accion === 'CERRADA' ? 'El cierre requiere evidencia y lo hace una persona distinta de quien corrigió.' : undefined}
        alConfirmar={async (comentario) => {
          let evidencia: number | undefined;
          if (archivo) {
            const fd = new FormData();
            fd.append('archivo', archivo);
            fd.append('bucket', 'documentos');
            evidencia = (await api<{ id: number }>('/archivos', { formulario: fd })).id;
          }
          await post(`/sig/alarmas/${a.id}/estado`, { estado: accion, comentario: comentario || undefined, evidencia_archivo_id: evidencia });
          setArchivo(null);
          aviso('Alarma actualizada');
          void recargar();
          alCambio();
        }}>
        {accion && accion !== 'EN_ANALISIS' && (
          <div className="campo"><Label>Evidencia (opcional: captura, acta)</Label>
            <input type="file" accept="image/*,application/pdf" onChange={(e) => setArchivo(e.target.files?.[0] ?? null)} /></div>
        )}
      </DialogoAccion>
    </div>
  );
}

export default function Alarmas() {
  const { id } = useParams();
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const estado = sp.get('estado') ?? 'ABIERTA,EN_ANALISIS,ESCALADA,CORREGIDA_SISTEMA,CORREGIDA_SIG,JUSTIFICADA';
  const filtros = { estado, severidad: sp.get('severidad'), solo_mias: sp.get('solo_mias'), vencidas: sp.get('vencidas'), tam: 200 };
  const { datos, error, cargando, recargar } = useDatos<any>('/sig/alarmas' + qs(filtros));
  const fijar = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    setSp(n);
  };
  const lista = (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Alarmas SIG</Title>} subheading={<span>{datos?.total ?? 0} alarmas</span>} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Estado</Label>
          <Select onChange={(e: any) => fijar('estado', e.detail.selectedOption.value)}>
            <Option value="">Abiertas y en gestión</Option>
            {['ABIERTA', 'EN_ANALISIS', 'ESCALADA', 'CORREGIDA_SISTEMA', 'CORREGIDA_SIG', 'JUSTIFICADA', 'CERRADA'].map((s) =>
              <Option key={s} value={s} selected={sp.get('estado') === s}>{etiqueta(s)}</Option>)}
          </Select></div>
        <div className="campo"><Label>Severidad</Label>
          <Select onChange={(e: any) => fijar('severidad', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option>{['ALTA', 'MEDIA', 'BAJA'].map((s) => <Option key={s} value={s} selected={sp.get('severidad') === s}>{etiqueta(s)}</Option>)}
          </Select></div>
        <div className="campo"><Label>Asignación</Label>
          <Select onChange={(e: any) => fijar('solo_mias', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option><Option value="true" selected={sp.get('solo_mias') === 'true'}>Solo las mías</Option></Select></div>
        <div className="campo"><Label>Plazo</Label>
          <Select onChange={(e: any) => fijar('vencidas', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option><Option value="true" selected={sp.get('vencidas') === 'true'}>Vencidas</Option></Select></div>
      </div>
      <MensajeError error={error} />
      <Cargando activo={cargando} />
      <List onItemClick={(e: any) => nav(`/sig/alarmas/${e.detail.item.dataset.id}${window.location.search}`)} noDataText="No hay alarmas con estos filtros">
        {(datos?.items ?? []).map((a: any) => (
          <ListItemStandard key={a.id} data-id={a.id} selected={String(a.id) === id} type="Navigation"
            description={`${a.codigo_sig ?? ''} · plazo ${fechaHora(a.plazo)}${a.vencida ? ' · VENCIDA' : ''}`}
            additionalText={etiqueta(a.estado)} additionalTextState={a.vencida ? 'Negative' : a.severidad === 'ALTA' ? 'Critical' : 'None'}
            icon={a.severidad === 'ALTA' ? 'error' : a.severidad === 'MEDIA' ? 'alert' : 'information'}>
            {a.titulo}
          </ListItemStandard>
        ))}
      </List>
    </DynamicPage>
  );
  return (
    <FlexibleColumnLayout style={{ height: 'calc(100vh - 7rem)' }} layout={id ? 'TwoColumnsMidExpanded' : 'OneColumn'}
      startColumn={lista} midColumn={id ? <div style={{ height: "100%", overflow: "auto" }}><DetalleAlarma key={id} id={id} alCambio={() => void recargar()} /></div> : undefined} />
  );
}
