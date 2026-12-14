// Estado de las integraciones (SIG, OT, ADMS, Hunter, Comercial): modo, última lectura y fallas.
import { Button, Card, CardHeader, DynamicPage, DynamicPageTitle, Tag, Text, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { Estado, MensajeError, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { fechaHora, numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';

const NOMBRES: Record<string, string> = { sig: 'SIG (ArcGIS)', ot: 'Órdenes de trabajo', adms: 'ADMS', hunter: 'GPS Hunter', comercial: 'Sistema comercial' };

export default function Conectores() {
  const aviso = useAviso();
  const { datos, error, recargar } = useDatos<any[]>('/admin/conectores');
  const [sel, setSel] = useState('sig');
  const ejec = useDatos<any>(`/admin/conectores/${sel}/ejecuciones`);
  const [ocupado, setOcupado] = useState<string | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Conectores</Title>}
      subheading={<span>Lecturas automáticas programadas. En modo simulado se usan datos ficticios de prueba.</span>} />}>
      <MensajeError error={error ?? err} />
      <div className="mosaicos">
        {(datos ?? []).map((c) => (
          <Card key={c.conector} header={<CardHeader titleText={NOMBRES[c.conector] ?? c.conector} subtitleText={`Modo: ${c.modo}`} interactive onClick={() => setSel(c.conector)}
            action={<Tag design={c.fallas_24h ? 'Negative' : 'Positive'}>{c.fallas_24h ? `${c.fallas_24h} fallas 24 h` : 'Sin fallas'}</Tag>} />}>
            <div style={{ padding: '0 1rem 1rem', display: 'grid', gap: 4 }}>
              <Text>Última ejecución: {fechaHora(c.ultima?.inicio)} {c.ultima && <Estado valor={c.ultima.ok ? 'OK' : 'ERROR'} />}</Text>
              <Text>Última exitosa: {fechaHora(c.ultima_exitosa)}</Text>
              {c.ultima?.error && <Text style={{ color: 'var(--sapNegativeTextColor)' }}>{c.ultima.error}</Text>}
              {c.conector !== 'hunter' && (
                <Button icon="synchronize" disabled={ocupado === c.conector} onClick={async () => {
                  setOcupado(c.conector); setErr(null);
                  try { const r = await post(`/admin/conectores/${c.conector}/ejecutar`); aviso(`Ejecutado: ${JSON.stringify(r).slice(0, 120)}`); void recargar(); if (sel === c.conector) void ejec.recargar(); }
                  catch (e) { setErr(e as Error); } finally { setOcupado(null); }
                }}>{ocupado === c.conector ? 'Ejecutando…' : 'Ejecutar ahora'}</Button>
              )}
            </div>
          </Card>
        ))}
      </div>
      <Seccion titulo={`Ejecuciones: ${NOMBRES[sel] ?? sel}`}>
        <MensajeError error={ejec.error} />
        <Tabla cargando={ejec.cargando} datos={ejec.datos?.items} filas={15} columnas={[
          { Header: 'Inicio', accessor: 'inicio', Cell: ({ value }) => fechaHora(value) },
          { Header: 'Fin', accessor: 'fin', Cell: ({ value }) => fechaHora(value) },
          { Header: 'Operación', accessor: 'operacion' },
          { Header: 'Registros', accessor: 'registros', hAlign: 'End', Cell: ({ value }) => numero(value) },
          { Header: 'Resultado', accessor: 'ok', Cell: ({ value }) => <Estado valor={value ? 'OK' : 'ERROR'} /> },
          { Header: 'Error', accessor: 'error', minWidth: 260 },
        ]} />
      </Seccion>
    </DynamicPage>
  );
}
