// Detalle de la solicitud: evidencia, alertas, recorrido GPS y flujo de aprobación (trabajador → jefe → director).
import { DynamicPage, DynamicPageTitle, MessageStrip, Text, Title, Toolbar, ToolbarButton, Timeline, TimelineItem } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Campo, Cargando, DialogoAccion, Estado, MensajeError, Rejilla, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import Mapa from '../../componentes/Mapa';
import { post } from '../../lib/api';
import { etiqueta, fecha, fechaHora, hora, numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const TIPO_EV: Record<string, string> = { OT: 'Orden de trabajo', REPORTE: 'Reporte diario', GPS: 'GPS del vehículo', INCIDENTE: 'Incidente', ADMS: 'Maniobra ADMS', TERMOGRAFIA: 'Termografía', SEGURIDAD: 'Seguridad industrial' };

export default function HoraExtra() {
  const { id } = useParams();
  const aviso = useAviso();
  const { usuario, tiene } = useSesion();
  const { datos: s, error, recargar } = useDatos<any>(`/horas-extras/${id}`);
  const ruta = useDatos<any[]>(`/horas-extras/${id}/recorrido`);
  const [accion, setAccion] = useState<string | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  if (error) return <MensajeError error={error} />;
  if (!s) return <Cargando activo />;
  const propia = s.persona.id === usuario?.persona_id;
  const alertas: any[] = s.alertas ?? [];
  const puedeJefe = s.estado === 'CONFIRMADA' && tiene('he.aprobar_jefe') && !propia;
  const puedeDirector = s.estado === 'APROBADA_JEFE' && s.requiere_director && tiene('he.aprobar_director') && !propia;
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Horas extras — {s.persona.nombres}</Title>}
      subheading={<span>{fecha(s.fecha)} · {hora(s.inicio)} a {hora(s.fin)} · <Estado valor={s.estado} /></span>}
      actionsBar={<Toolbar design="Transparent">
        {propia && s.estado === 'GENERADA' && <ToolbarButton text="Confirmar" design="Emphasized" onClick={() => setAccion('CONFIRMAR')} />}
        {(propia || tiene('he.aprobar_jefe')) && ['GENERADA', 'CONFIRMADA'].includes(s.estado) && <ToolbarButton text="Volver a buscar evidencia" icon="refresh" onClick={async () => {
          try { await post(`/horas-extras/${s.id}/reevaluar`); aviso('Evidencia actualizada'); void recargar(); } catch (e) { setErr(e as Error); } }} />}
        {(puedeJefe || puedeDirector) && <ToolbarButton text="Aprobar" design="Positive" onClick={() => setAccion('APROBADO')} />}
        {(puedeJefe || puedeDirector) && <ToolbarButton text="Rechazar" design="Negative" onClick={() => setAccion('RECHAZADO')} />}
      </Toolbar>} />}>
      <MensajeError error={err} />
      {alertas.map((a) => (
        <MessageStrip key={a.codigo} design={a.severidad === 'ALTA' ? 'Negative' : 'Critical'} hideCloseButton style={{ marginBottom: 6 }}>
          <b>{etiqueta(a.codigo)}:</b> {a.mensaje}
        </MessageStrip>
      ))}
      <Seccion titulo="Resumen">
        <Text>{s.resumen}</Text>
        <Rejilla>
          <Campo etiqueta="Horas solicitadas">{numero(s.horas_solicitadas, 2)}</Campo>
          <Campo etiqueta="Horas respaldadas">{numero(s.horas_respaldadas, 2)} ({numero(s.porcentaje_respaldo)} %)</Campo>
          <Campo etiqueta="Suplementarias (50 %)">{numero(s.horas_recargo_50, 2)}</Campo>
          <Campo etiqueta="Extraordinarias (100 %)">{numero(s.horas_recargo_100, 2)}</Campo>
          <Campo etiqueta="Cargo / régimen">{s.persona.cargo} · {etiqueta(s.persona.regimen)}</Campo>
          <Campo etiqueta="Requiere director">{s.requiere_director ? 'Sí' : 'No'}</Campo>
          <Campo etiqueta="Motivo">{s.motivo}</Campo>
        </Rejilla>
      </Seccion>
      <div className="lado-a-lado">
        <Seccion titulo={`Evidencia (${s.evidencias.length})`}>
          <Tabla filas={10} datos={s.evidencias} columnas={[
            { Header: 'Tipo', accessor: 'tipo', width: 150, Cell: ({ value }) => TIPO_EV[value] ?? value },
            { Header: 'Desde', accessor: 'inicio', width: 110, Cell: ({ value }) => hora(value) },
            { Header: 'Hasta', accessor: 'fin', width: 110, Cell: ({ value }) => hora(value) },
            { Header: 'Descripción', accessor: 'descripcion', minWidth: 240 },
          ]} />
        </Seccion>
        <Seccion titulo="Recorrido del vehículo (Hunter)">
          <Mapa alto={320} linea={(ruta.datos ?? []).map((p) => [p.lat, p.lon] as [number, number])}
            puntos={s.evidencias.filter((e: any) => e.lat).map((e: any) => ({ id: e.id, lat: Number(e.lat), lon: Number(e.lon),
              color: e.tipo === 'GPS' ? '#e76500' : '#36a41d', titulo: TIPO_EV[e.tipo] ?? e.tipo, detalle: `${hora(e.inicio)} ${e.descripcion ?? ''}` }))} />
        </Seccion>
      </div>
      <Seccion titulo="Aprobaciones">
        <Timeline>
          <TimelineItem icon="create" titleText="Generada" subtitleText={fechaHora(s.generada_en)} />
          {s.confirmada_en && <TimelineItem icon="accept" titleText="Confirmada por el trabajador" subtitleText={fechaHora(s.confirmada_en)} />}
          {s.aprobaciones.map((a: any) => (
            <TimelineItem key={a.id} icon={a.decision === 'APROBADO' ? 'approvals' : 'decline'} titleText={`${etiqueta(a.nivel)}: ${etiqueta(a.decision)}`}
              subtitleText={`${fechaHora(a.fecha)} · ${a.usuario}`}>{a.comentario}</TimelineItem>
          ))}
          {s.exportada_en && <TimelineItem icon="excel-attachment" titleText="Exportada a Talento Humano" subtitleText={fechaHora(s.exportada_en)} />}
        </Timeline>
      </Seccion>
      <DialogoAccion abierto={!!accion} titulo={accion === 'CONFIRMAR' ? 'Confirmar solicitud' : accion === 'APROBADO' ? 'Aprobar' : 'Rechazar'}
        texto={alertas.length ? 'La solicitud tiene alertas: indique la justificación.' : undefined}
        comentario={accion === 'CONFIRMAR' ? 'Motivo / justificación' : 'Comentario'} obligatorio={alertas.length > 0 || accion === 'RECHAZADO'}
        diseno={accion === 'RECHAZADO' ? 'Negative' : 'Emphasized'} alCerrar={() => setAccion(null)}
        alConfirmar={async (c) => {
          if (accion === 'CONFIRMAR') await post(`/horas-extras/${s.id}/confirmar`, { motivo: c || undefined });
          else await post(`/horas-extras/${s.id}/decision`, { decision: accion, comentario: c || undefined });
          aviso('Registrado');
          void recargar();
        }} />
    </DynamicPage>
  );
}
