// Talento Humano: exportación de horas extras aprobadas (Excel).
import { Button, DynamicPage, DynamicPageTitle, MessageStrip, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { descargar } from '../../lib/api';
import { fecha, numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';

export default function Exportar() {
  const aviso = useAviso();
  const { datos, error, cargando, recargar } = useDatos<any>('/horas-extras?estado=APROBADA&tam=500');
  const [err, setErr] = useState<Error | null>(null);
  const total = (k: string) => (datos?.items ?? []).reduce((a: number, s: any) => a + Number(s[k] ?? 0), 0);
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Exportar horas extras a Talento Humano</Title>}
      actionsBar={<Button design="Emphasized" icon="excel-attachment" disabled={!datos?.items?.length} onClick={async () => {
        try { await descargar('/horas-extras/exportar', `horas-extras-${new Date().toISOString().slice(0, 10)}.xlsx`, 'POST', {}); aviso('Exportación generada'); void recargar(); }
        catch (e) { setErr(e as Error); }
      }}>Exportar aprobadas</Button>} />}>
      <MensajeError error={error ?? err} />
      <MessageStrip hideCloseButton style={{ marginBottom: 8 }}>
        {datos?.items?.length ?? 0} solicitudes aprobadas · {numero(total('horas_recargo_50'), 2)} h al 50 % · {numero(total('horas_recargo_100'), 2)} h al 100 %. Al exportar quedan marcadas como exportadas.
      </MessageStrip>
      <Tabla cargando={cargando} datos={datos?.items} columnas={[
        { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fecha(value) },
        { Header: 'Persona', accessor: 'persona.nombres', minWidth: 200 },
        { Header: 'Cargo', accessor: 'persona.cargo' },
        { Header: '50 %', accessor: 'horas_recargo_50', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
        { Header: '100 %', accessor: 'horas_recargo_100', hAlign: 'End', Cell: ({ value }) => numero(value, 2) },
      ]} />
    </DynamicPage>
  );
}
