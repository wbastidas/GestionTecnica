// Tablero del centro de incidentes y estado del lector de WhatsApp.
import { Card, CardHeader, DynamicPage, DynamicPageTitle, MessageStrip, Option, Select, Text, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Barras, Campo, Estado, MensajeError, Prioridad, Rejilla, Seccion, Tabla } from '../../componentes/Comunes';
import Mapa from '../../componentes/Mapa';
import { etiqueta, fechaHora, numero, PRIORIDADES } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export const COLORES_PRIORIDAD: Record<string, string> = { Crítica: '#bb0000', Alta: '#e76500', Media: '#0a6ed1', Baja: '#6a6d70' };

function Lector({ completo }: { completo: boolean }) {
  const { datos, error } = useDatos<any>('/incidentes/lector');
  if (error) return <MensajeError error={error} />;
  const a = datos?.actual;
  return (
    <Seccion titulo="Lector de WhatsApp (solo lectura)">
      {a?.alerta && (
        <MessageStrip design="Negative" hideCloseButton style={{ marginBottom: 8 }}>
          {a.estado === 'REQUIERE_QR' ? 'La sesión de WhatsApp pide escanear el código QR: un administrador debe volver a vincular el teléfono.'
            : a.estado === 'SIN_LATIDO' ? 'El lector no reporta actividad: revise el servicio.' : `Estado del lector: ${etiqueta(a.estado)}. ${a.detalle ?? ''}`}
        </MessageStrip>
      )}
      <Rejilla>
        <Campo etiqueta="Estado"><Estado valor={a?.estado} /></Campo>
        <Campo etiqueta="Último latido">{fechaHora(a?.ultimo_latido)}</Campo>
        <Campo etiqueta="Mensajes leídos">{numero(a?.mensajes_leidos)}</Campo>
        <Campo etiqueta="Detalle">{a?.detalle}</Campo>
      </Rejilla>
      {completo && (
        <Tabla filas={15} datos={datos?.historial} columnas={[
          { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fechaHora(value) },
          { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
          { Header: 'Mensajes leídos', accessor: 'mensajes_leidos', hAlign: 'End' },
          { Header: 'Detalle', accessor: 'detalle', minWidth: 260 },
        ]} />
      )}
    </Seccion>
  );
}

export default function Tablero() {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const { tiene } = useSesion();
  const soloLector = pathname.endsWith('/lector');
  const [horas, setHoras] = useState(24);
  const { datos: t, error } = useDatos<any>(soloLector ? null : `/incidentes/tablero?horas=${horas}`);
  const mapa = useDatos<any>(soloLector ? null : '/incidentes/mapa?dias=30');
  const tipos = useDatos<any[]>('/incidentes/tipos');
  const nombre = (c: string) => tipos.datos?.find((x) => x.codigo === c)?.nombre ?? etiqueta(c);
  if (soloLector) {
    return <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Lector de WhatsApp</Title>} />}><Lector completo /></DynamicPage>;
  }
  const tp = t?.tiempos_promedio_min ?? {};
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Centro de incidentes</Title>}
      subheading={<span>Indicadores desde {fechaHora(t?.desde)}</span>}
      actionsBar={<Select style={{ width: '12rem' }} onChange={(e: any) => setHoras(Number(e.detail.selectedOption.value))} accessibleName="Período">
        {[[24, 'Últimas 24 h'], [72, 'Últimos 3 días'], [168, 'Última semana'], [720, 'Últimos 30 días']].map(([v, n]) =>
          <Option key={v} value={String(v)} selected={horas === v}>{n}</Option>)}
      </Select>} />}>
      <MensajeError error={error} />
      {t?.criticos_sin_asignar > 0 && (
        <MessageStrip design="Negative" hideCloseButton style={{ marginBottom: 8 }}>
          {t.criticos_sin_asignar} incidente(s) de prioridad crítica o alta sin cuadrilla asignada.
        </MessageStrip>
      )}
      {t?.lector?.alerta && (
        <MessageStrip design="Critical" hideCloseButton style={{ marginBottom: 8 }}>
          Lector de WhatsApp: {etiqueta(t.lector.estado)}. {t.lector.detalle ?? ''} — los reportes por WhatsApp podrían no estar llegando.
        </MessageStrip>
      )}
      {t && (
        <div className="mosaicos">
          <Card header={<CardHeader titleText="Abiertos" subtitleText={`${t.recibidos} recibidos en el período`} />}>
            <div style={{ padding: '0 1rem 1rem' }}>
              <div className="cifra">{t.total_abiertos}</div>
              <Barras alto={10} colores={COLORES_PRIORIDAD} datos={[1, 2, 3, 4].map((p) => ({ etiqueta: PRIORIDADES[p].texto, valor: t.por_prioridad[p] ?? 0 }))} />
            </div>
          </Card>
          <Card header={<CardHeader titleText="Por estado (abiertos)" />}>
            <div style={{ padding: '0 1rem 1rem' }}>
              <Barras alto={10} datos={Object.entries(t.abiertos).map(([k, v]) => ({ etiqueta: etiqueta(k), valor: v as number }))} />
            </div>
          </Card>
          <Card header={<CardHeader titleText="Tiempos promedio" subtitleText="minutos" />}>
            <div style={{ padding: '0 1rem 1rem' }}>
              <Rejilla min={110}>
                <Campo etiqueta="Validar">{numero(tp.validacion, 1)}</Campo>
                <Campo etiqueta="Asignar">{numero(tp.asignacion, 1)}</Campo>
                <Campo etiqueta="Traslado">{numero(tp.traslado, 1)}</Campo>
                <Campo etiqueta="Atención">{numero(tp.atencion, 1)}</Campo>
                <Campo etiqueta="Resolución">{numero(tp.total_resolucion, 1)}</Campo>
              </Rejilla>
            </div>
          </Card>
          <Card header={<CardHeader titleText="Por origen" />}>
            <div style={{ padding: '0 1rem 1rem' }}>
              <Barras alto={10} datos={Object.entries(t.por_origen).map(([k, v]) => ({ etiqueta: etiqueta(k), valor: v as number }))} />
            </div>
          </Card>
        </div>
      )}
      <div className="lado-a-lado">
        <Seccion titulo="Tipos de incidente en el período">
          <Barras datos={(t?.por_tipo ?? []).slice(0, 12).map((x: any) => ({ etiqueta: nombre(x.tipo), valor: x.n }))} />
        </Seccion>
        <Seccion titulo="Mapa: abiertos y calor de 30 días">
          <Mapa alto={340} calor={mapa.datos?.calor}
            puntos={(mapa.datos?.abiertos ?? []).map((x: any) => ({ id: x.id, lat: x.lat, lon: x.lon, color: COLORES_PRIORIDAD[PRIORIDADES[x.prioridad].texto],
              titulo: `${x.codigo} · ${etiqueta(x.tipo)}`, detalle: etiqueta(x.estado) }))}
            alClicPunto={(id) => nav(`/incidentes/${id}`)} />
          {(mapa.datos?.salidas_adms ?? []).length > 0 && <Text>Salidas activas en ADMS: {mapa.datos.salidas_adms.map((e: any) => e.descripcion ?? e.id_origen).join(', ')}</Text>}
        </Seccion>
      </div>
      {(t?.posibles_fallas_mayores ?? []).length > 0 && (
        <Seccion titulo="Posibles fallas mayores">
          <Tabla datos={t.posibles_fallas_mayores} alClic={(x) => nav(`/incidentes/${x.id}`)} filas={6} columnas={[
            { Header: 'Código', accessor: 'codigo' },
            { Header: 'Tipo', accessor: 'tipo', Cell: ({ value }) => nombre(value) },
            { Header: 'Prioridad', accessor: 'prioridad', Cell: ({ value }) => <Prioridad valor={value} /> },
            { Header: 'Reportes', accessor: 'num_reportes', hAlign: 'End' },
            { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
            { Header: 'Dirección', accessor: 'direccion', minWidth: 200 },
          ]} />
        </Seccion>
      )}
      {tiene('inc.ver') && <Lector completo={false} />}
    </DynamicPage>
  );
}
