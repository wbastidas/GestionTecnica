// Bitácora de auditoría (solo agregar, encadenada con huellas SHA-256).
import { Button, Dialog, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { Fecha, MensajeError, Tabla } from '../../componentes/Comunes';
import { get, qs } from '../../lib/api';
import { deLocalInput, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';

export default function Auditoria() {
  const [f, setF] = useState({ usuario: '', accion: '', entidad: '', entidad_id: '', desde: '', hasta: '' });
  const [filtro, setFiltro] = useState(f);
  const [pagina, setPagina] = useState(1);
  const { datos, error, cargando } = useDatos<any>('/admin/auditoria' + qs({
    ...filtro, desde: filtro.desde ? deLocalInput(filtro.desde + 'T00:00') : '', hasta: filtro.hasta ? deLocalInput(filtro.hasta + 'T23:59') : '', pagina }));
  const [verif, setVerif] = useState<any>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [det, setDet] = useState<any>(null);
  const campo = (k: keyof typeof f, n: string, ph = '') => (
    <div className="campo"><Label>{n}</Label><Input value={f[k]} placeholder={ph} onInput={(e: any) => setF({ ...f, [k]: e.target.value })} /></div>
  );
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Auditoría</Title>}
      subheading={<span>Registro inalterable de las acciones: la base de datos rechaza modificaciones y cada registro incluye la huella del anterior.</span>}
      actionsBar={<Button icon="shield" onClick={async () => { setErr(null); try { setVerif(await get('/admin/auditoria/verificar')); } catch (e) { setErr(e as Error); } }}>Verificar integridad</Button>} />}>
      {verif && (
        <MessageStrip design={verif.integra ? 'Positive' : 'Negative'} style={{ marginBottom: 8 }} onClose={() => setVerif(null)}>
          {verif.integra ? `Cadena íntegra: ${verif.revisados} registros verificados.` : `ALTERACIÓN DETECTADA en el registro ${verif.registro_id} (revisados ${verif.revisados}).`}
        </MessageStrip>
      )}
      <div className="barra-filtros">
        {campo('usuario', 'Usuario')}
        {campo('accion', 'Acción (prefijo)', 'p. ej. TRAFO_, DATO_PERSONAL')}
        {campo('entidad', 'Entidad', 'transformador, incidente…')}
        {campo('entidad_id', 'Id de entidad')}
        <div className="campo"><Label>Desde</Label><Fecha valor={f.desde} alCambiar={(v) => setF({ ...f, desde: v })} /></div>
        <div className="campo"><Label>Hasta</Label><Fecha valor={f.hasta} alCambiar={(v) => setF({ ...f, hasta: v })} /></div>
        <div className="campo"><Label>&nbsp;</Label><Button design="Emphasized" onClick={() => { setPagina(1); setFiltro(f); }}>Filtrar</Button></div>
      </div>
      <MensajeError error={error ?? err} />
      <Tabla cargando={cargando} datos={datos?.items} filas={20} alClic={setDet} columnas={[
        { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Usuario', accessor: 'username' },
        { Header: 'Acción', accessor: 'accion', minWidth: 180 },
        { Header: 'Entidad', accessor: 'entidad' },
        { Header: 'Id', accessor: 'entidad_id', width: 90 },
        { Header: 'IP', accessor: 'ip' },
        { Header: 'Huella', accessor: 'huella', Cell: ({ value }) => <code>{String(value).slice(0, 12)}…</code> },
      ]} />
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
        <Button disabled={pagina <= 1} onClick={() => setPagina(pagina - 1)}>Anterior</Button>
        <span style={{ alignSelf: 'center' }}>Página {pagina} de {Math.max(1, Math.ceil((datos?.total ?? 0) / (datos?.tam ?? 100)))}</span>
        <Button disabled={pagina * (datos?.tam ?? 100) >= (datos?.total ?? 0)} onClick={() => setPagina(pagina + 1)}>Siguiente</Button>
      </div>
      <Dialog open={!!det} headerText={`Registro ${det?.id ?? ''}`} onClose={() => setDet(null)} style={{ width: 'min(40rem, 96vw)' }}
        footer={<Button design="Transparent" onClick={() => setDet(null)}>Cerrar</Button>}>
        <pre style={{ whiteSpace: 'pre-wrap', fontSize: '0.8rem' }}>{JSON.stringify(det, null, 2)}</pre>
      </Dialog>
    </DynamicPage>
  );
}
