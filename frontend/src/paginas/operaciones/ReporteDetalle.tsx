// Detalle del reporte: confirmaciones de los integrantes, revisión y aprobación del jefe, PDF con el formato actual.
import { Button, DynamicPage, DynamicPageTitle, Label, List, ListItemStandard, MessageStrip, Title, Toolbar, ToolbarButton } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Campo, DialogoAccion, Estado, MensajeError, Rejilla, Seccion, Tabla, useAviso, Cargando } from '../../componentes/Comunes';
import { descargar, post } from '../../lib/api';
import { etiqueta, fecha, fechaHora, hora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export default function ReporteDetalle() {
  const { id } = useParams();
  const nav = useNavigate();
  const aviso = useAviso();
  const { usuario, tiene } = useSesion();
  const { datos: r, error, recargar } = useDatos<any>(`/reportes/${id}`);
  const [decision, setDecision] = useState<string | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  if (error) return <MensajeError error={error} />;
  if (!r) return <Cargando activo />;
  const mio = r.integrantes.find((i: any) => i.persona_id === usuario?.persona_id);
  const esIntegrante = !!mio;
  const editable = ['BORRADOR', 'DEVUELTO'].includes(r.estado) && esIntegrante;
  const revisable = ['ENVIADO', 'REVISADO'].includes(r.estado) && tiene('reporte.aprobar') && !esIntegrante && r.creado_por !== usuario?.id;
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Reporte {r.hoja_numero ?? '(borrador)'}</Title>}
      subheading={<span>{fecha(r.fecha)} · Cuadrilla {r.cuadrilla.codigo} · <Estado valor={r.estado} /></span>}
      actionsBar={<Toolbar design="Transparent">
        {editable && <ToolbarButton text="Corregir" icon="edit" onClick={() => nav(`/reportes/${r.id}/editar`)} />}
        {editable && r.estado === 'BORRADOR' && <ToolbarButton text="Enviar" design="Emphasized" onClick={async () => {
          try { await post(`/reportes/${r.id}/enviar`); aviso('Reporte enviado'); void recargar(); } catch (e) { setErr(e as Error); } }} />}
        {mio && !mio.confirmado_en && r.estado !== 'BORRADOR' && <ToolbarButton text="Confirmar mi participación" design="Emphasized" onClick={async () => {
          try { await post(`/reportes/${r.id}/confirmar`); aviso('Participación confirmada'); void recargar(); } catch (e) { setErr(e as Error); } }} />}
        {revisable && r.estado === 'ENVIADO' && <ToolbarButton text="Marcar revisado" onClick={() => setDecision('REVISADO')} />}
        {revisable && <ToolbarButton text="Aprobar" design="Positive" onClick={() => setDecision('APROBADO')} />}
        {revisable && <ToolbarButton text="Devolver" design="Negative" onClick={() => setDecision('DEVUELTO')} />}
        <ToolbarButton text="PDF" icon="pdf-attachment" onClick={() => void descargar(`/reportes/${r.id}/pdf`, `reporte-${r.hoja_numero ?? r.id}.pdf`)} />
      </Toolbar>} />}>
      <MensajeError error={err} />
      {r.estado === 'DEVUELTO' && <MessageStrip design="Negative" hideCloseButton>Devuelto: {r.observacion_revision}</MessageStrip>}
      {r.validaciones?.length > 0 && <MessageStrip design="Critical" hideCloseButton>Pendiente de corregir: {r.validaciones.join(' · ')}</MessageStrip>}
      <Seccion titulo="Cuadrilla y confirmaciones">
        <Rejilla>
          <Campo etiqueta="Unidad">{r.unidad}</Campo>
          <Campo etiqueta="Vehículo">{r.cuadrilla.vehiculo_placa}</Campo>
          <Campo etiqueta="Jornada">{hora(r.hora_inicio)} – {hora(r.hora_fin)}</Campo>
          <Campo etiqueta="Elaborado por">{r.creado_por_nombre}</Campo>
          <Campo etiqueta="Enviado">{fechaHora(r.enviado_en)}</Campo>
          <Campo etiqueta="Aprobado">{fechaHora(r.aprobado_en)}</Campo>
        </Rejilla>
        <List style={{ marginTop: 8 }}>
          {r.integrantes.map((i: any) => (
            <ListItemStandard key={i.persona_id} description={etiqueta(i.rol)} additionalText={i.confirmado_en ? `Confirmó ${fechaHora(i.confirmado_en)}` : 'Pendiente de confirmar'}
              additionalTextState={i.confirmado_en ? 'Positive' : 'Critical'} icon="employee">{i.nombres}</ListItemStandard>
          ))}
        </List>
        {r.firma_url && <div style={{ marginTop: 8 }}><Label>Firma del jefe de guardia</Label><br />
          <img src={r.firma_url} alt="Firma del jefe de guardia" style={{ maxWidth: 260, border: '1px solid var(--sapList_BorderColor)', borderRadius: 6, background: '#fff' }} /></div>}
      </Seccion>
      <Seccion titulo={`Actividades (${r.actividades.length})`}>
        <Tabla filas={Math.min(12, Math.max(3, r.actividades.length))} datos={r.actividades} columnas={[
          { Header: 'Inicio', accessor: 'hora_inicio', width: 80, Cell: ({ value }) => hora(value) },
          { Header: 'Fin', accessor: 'hora_fin', width: 80, Cell: ({ value }) => hora(value) },
          { Header: 'Actividad', accessor: 'actividad.descripcion', minWidth: 170 },
          { Header: 'OT', accessor: 'ot.id_origen' },
          { Header: 'Poste', accessor: 'poste_codigo' },
          { Header: 'Dirección', accessor: 'direccion', minWidth: 180 },
          { Header: 'Transformador', accessor: 'transformador_instalado_serie', Cell: ({ row }) => [row.original.transformador_retirado_serie && `Ret: ${row.original.transformador_retirado_serie}`, row.original.transformador_instalado_serie && `Inst: ${row.original.transformador_instalado_serie}`].filter(Boolean).join(' · ') || '' },
          { Header: 'Materiales', accessor: 'materiales', minWidth: 200, Cell: ({ value }) => (value ?? []).map((m: any) => `${m.cantidad} ${m.unidad} ${m.descripcion} (${m.tipo.toLowerCase()})`).join('; ') },
          { Header: 'Eventos', accessor: 'eventos_generados', width: 90, Cell: ({ value }) => value?.length ? `${value.length} creado(s)` : '' },
        ]} />
      </Seccion>
      <DialogoAccion abierto={!!decision} titulo={decision === 'APROBADO' ? 'Aprobar reporte' : decision === 'DEVUELTO' ? 'Devolver reporte' : 'Marcar como revisado'}
        comentario="Observación" obligatorio={decision === 'DEVUELTO'} diseno={decision === 'DEVUELTO' ? 'Negative' : 'Emphasized'}
        alCerrar={() => setDecision(null)} alConfirmar={async (obs) => {
          await post(`/reportes/${r.id}/decision`, { decision, observacion: obs || undefined });
          aviso('Decisión registrada');
          void recargar();
        }}>
        {decision === 'APROBADO' && <Label>Para aprobar, todos los integrantes deben haber confirmado su participación.</Label>}
      </DialogoAccion>
      <Button design="Transparent" icon="nav-back" onClick={() => nav('/reportes')}>Volver</Button>
    </DynamicPage>
  );
}
