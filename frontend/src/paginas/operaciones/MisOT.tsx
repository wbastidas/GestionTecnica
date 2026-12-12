// Inicio de la cuadrilla: OT del día, acceso al reporte diario e incidentes asignados.
import { Button, Card, CardHeader, DynamicPage, DynamicPageTitle, List, ListItemStandard, MessageStrip, Title } from '@ui5/webcomponents-react';
import { useNavigate } from 'react-router-dom';
import { MensajeError, Prioridad, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { etiqueta, hora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';

export default function MisOT() {
  const nav = useNavigate();
  const aviso = useAviso();
  const { datos, error, recargar } = useDatos<any>('/mis-ot');
  const inc = useDatos<any>('/incidentes?asignados=true&estado=ABIERTOS');
  if (datos && !datos.cuadrilla) return <MessageStrip hideCloseButton>Su usuario no pertenece a una cuadrilla.</MessageStrip>;
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Mis órdenes de trabajo</Title>}
      subheading={<span>{datos?.cuadrilla ? `Cuadrilla ${datos.cuadrilla.codigo} · ${datos.integrantes.map((p: any) => p.nombres.split(' ')[0]).join(', ')}` : ''}</span>}
      actionsBar={<>
        <Button icon="synchronize" onClick={async () => { const r = await post('/ot/sincronizar', { dias: 1 }); aviso(`${r.leidas} OT leídas`); void recargar(); }}>Actualizar OT</Button>
        <Button design="Emphasized" icon="activity-2" onClick={() => nav('/reportes/nuevo')}>Reporte diario</Button>
      </>} />}>
      <MensajeError error={error} />
      {(inc.datos?.items?.length ?? 0) > 0 && (
        <Card header={<CardHeader titleText="Incidentes asignados a la cuadrilla" />} style={{ marginBottom: '1rem' }}>
          <List onItemClick={(e: any) => nav(`/incidentes/${e.detail.item.dataset.id}`)}>
            {inc.datos.items.map((i: any) => (
              <ListItemStandard key={i.id} data-id={i.id} type="Navigation" description={i.direccion ?? 'Sin dirección'} additionalText={etiqueta(i.estado)}>
                <Prioridad valor={i.prioridad} /> {i.codigo} · {etiqueta(i.tipo)}
              </ListItemStandard>
            ))}
          </List>
        </Card>
      )}
      <Card header={<CardHeader titleText="Órdenes de trabajo" subtitleText="Leídas del sistema propio de CNEL" />}>
        <List noDataText="No hay OT asignadas">
          {(datos?.ots ?? []).map((o: any) => (
            <ListItemStandard key={o.id} description={`${o.direccion ?? ''}${o.poste_codigo ? ' · poste ' + o.poste_codigo : ''}`}
              additionalText={`${hora(o.fecha_asignacion)} · ${etiqueta(o.estado)}`} icon={o.tipo === 'EMERGENCIA' ? 'alert' : 'task'}>
              {o.id_origen} — {o.descripcion}
            </ListItemStandard>
          ))}
        </List>
      </Card>
    </DynamicPage>
  );
}
