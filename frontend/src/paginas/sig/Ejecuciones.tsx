// Resumen de cada verificación contra el SIG.
import { Button, DynamicPage, DynamicPageTitle, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { Estado, MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export default function Ejecuciones() {
  const aviso = useAviso();
  const { tiene } = useSesion();
  const { datos, error, cargando, recargar } = useDatos<any>('/sig/ejecuciones');
  const [err, setErr] = useState<Error | null>(null);
  const [ocupado, setOcupado] = useState(false);
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Verificaciones contra el SIG</Title>}
      actionsBar={tiene('sig.sincronizar') ? <Button design="Emphasized" icon="synchronize" disabled={ocupado} onClick={async () => {
        setOcupado(true); setErr(null);
        try { const r = await post('/sig/ejecuciones'); aviso(`Verificación ${etiqueta(r.estado)}: ${r.alarmas_creadas} alarmas nuevas`); void recargar(); }
        catch (e) { setErr(e as Error); } finally { setOcupado(false); }
      }}>Verificar ahora</Button> : undefined} />}>
      <MensajeError error={error ?? err} />
      <Tabla cargando={cargando} datos={datos?.items} columnas={[
        { Header: 'Inicio', accessor: 'inicio', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Tipo', accessor: 'tipo', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
        { Header: 'Leídos', accessor: 'leidos', hAlign: 'End' },
        { Header: 'Nuevos', accessor: 'nuevos', hAlign: 'End' },
        { Header: 'Cambiados', accessor: 'cambiados', hAlign: 'End' },
        { Header: 'Desaparecidos', accessor: 'desaparecidos', hAlign: 'End' },
        { Header: 'Alarmas', accessor: 'alarmas_creadas', hAlign: 'End' },
        { Header: 'Error', accessor: 'error' },
      ]} />
    </DynamicPage>
  );
}
