// Parámetros del sistema con doble aprobación: un administrador propone y otro aprueba.
import { Bar, Button, Dialog, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, Tag, TextArea, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { MensajeError, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const mostrar = (v: unknown) => (typeof v === 'object' ? JSON.stringify(v) : String(v));

function interpretar(texto: string, anterior: unknown): unknown {
  if (typeof anterior === 'number') {
    const n = Number(texto.replace(',', '.'));
    if (Number.isNaN(n)) throw new Error('Debe ser un número');
    return n;
  }
  if (typeof anterior === 'boolean') return ['true', 'sí', 'si', '1'].includes(texto.trim().toLowerCase());
  if (typeof anterior === 'object') {
    try { return JSON.parse(texto); } catch { throw new Error('Formato JSON inválido'); }
  }
  return texto;
}

export default function Parametros() {
  const aviso = useAviso();
  const { usuario, tiene } = useSesion();
  const params = useDatos<any[]>('/admin/parametros');
  const cambios = useDatos<any[]>('/admin/parametros/cambios?estado=PENDIENTE');
  const historial = useDatos<any[]>('/admin/parametros/cambios?estado=');
  const [ed, setEd] = useState<any>(null);
  const [err, setErr] = useState<Error | null>(null);
  const editable = tiene('admin.parametros');
  const recargar = () => { void params.recargar(); void cambios.recargar(); void historial.recargar(); };

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Parámetros</Title>}
      subheading={<span>Umbrales, plazos y reglas. Todo cambio queda pendiente hasta que otro administrador lo apruebe.</span>} />}>
      <MensajeError error={params.error ?? err} />
      {(cambios.datos ?? []).length > 0 && (
        <Seccion titulo={`Cambios pendientes de aprobación (${cambios.datos!.length})`}>
          <Tabla filas={Math.min(8, cambios.datos!.length)} datos={cambios.datos} columnas={[
            { Header: 'Parámetro', accessor: 'clave', minWidth: 200 },
            { Header: 'Actual', accessor: 'valor_anterior', Cell: ({ value }) => mostrar(value) },
            { Header: 'Propuesto', accessor: 'valor_nuevo', Cell: ({ value }) => <b>{mostrar(value)}</b> },
            { Header: 'Motivo', accessor: 'motivo', minWidth: 200 },
            { Header: 'Propuesto por', accessor: 'solicitado_por_nombre' },
            { Header: 'Fecha', accessor: 'solicitado_en', Cell: ({ value }) => fechaHora(value) },
            { Header: '', accessor: 'id', width: 200, Cell: ({ row }) => editable && row.original.solicitado_por !== usuario?.id ? (
              <span style={{ display: 'flex', gap: 4 }}>
                {(['APROBADO', 'RECHAZADO'] as const).map((d) => (
                  <Button key={d} design={d === 'APROBADO' ? 'Positive' : 'Negative'} onClick={async (e: any) => {
                    e.stopPropagation();
                    try { await post(`/admin/parametros/cambios/${row.original.id}/decision`, { decision: d }); aviso(d === 'APROBADO' ? 'Cambio aplicado' : 'Cambio rechazado'); recargar(); }
                    catch (x) { setErr(x as Error); }
                  }}>{d === 'APROBADO' ? 'Aprobar' : 'Rechazar'}</Button>
                ))}
              </span>
            ) : <span>Espera otro administrador</span> },
          ]} />
        </Seccion>
      )}
      <Seccion titulo="Parámetros vigentes">
        <Tabla cargando={params.cargando} filas={20} datos={params.datos}
          alClic={editable ? (p) => { if (!p.cambio_pendiente) { setErr(null); setEd({ ...p, texto: mostrar(p.valor), motivo: '' }); } } : undefined}
          columnas={[
            { Header: 'Módulo', accessor: 'modulo', width: 110, Cell: ({ value }) => etiqueta(value) },
            { Header: 'Parámetro', accessor: 'clave', minWidth: 200 },
            { Header: 'Valor', accessor: 'valor', Cell: ({ value, row }) => <span>{mostrar(value)} {row.original.cambio_pendiente && <Tag design="Critical">cambio pendiente</Tag>}</span> },
            { Header: 'Descripción', accessor: 'descripcion', minWidth: 320 },
            { Header: 'Actualizado', accessor: 'actualizado_en', Cell: ({ value }) => fechaHora(value) },
          ]} />
      </Seccion>
      <Seccion titulo="Historial de cambios">
        <Tabla filas={8} datos={(historial.datos ?? []).filter((c) => c.estado !== 'PENDIENTE')} columnas={[
          { Header: 'Parámetro', accessor: 'clave' },
          { Header: 'De', accessor: 'valor_anterior', Cell: ({ value }) => mostrar(value) },
          { Header: 'A', accessor: 'valor_nuevo', Cell: ({ value }) => mostrar(value) },
          { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => etiqueta(value) },
          { Header: 'Propuesto por', accessor: 'solicitado_por_nombre' },
          { Header: 'Resuelto', accessor: 'resuelto_en', Cell: ({ value }) => fechaHora(value) },
        ]} />
      </Seccion>
      <Dialog open={!!ed} headerText={`Proponer cambio: ${ed?.clave ?? ''}`} onClose={() => setEd(null)} style={{ width: 'min(34rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<><Button design="Emphasized" onClick={async () => {
          setErr(null);
          try {
            await post('/admin/parametros/cambios', { clave: ed.clave, valor: interpretar(ed.texto, ed.valor), motivo: ed.motivo });
            aviso('Cambio propuesto; queda pendiente de aprobación'); setEd(null); recargar();
          } catch (e) { setErr(e as Error); }
        }}>Proponer</Button><Button design="Transparent" onClick={() => setEd(null)}>Cancelar</Button></>} />}>
        {ed && (
          <div className="formulario">
            <MessageStrip hideCloseButton className="ancho">{ed.descripcion}</MessageStrip>
            <div className="campo ancho"><Label required>Nuevo valor (actual: {mostrar(ed.valor)})</Label><Input value={ed.texto} onInput={(e: any) => setEd({ ...ed, texto: e.target.value })} /></div>
            <div className="campo ancho"><Label required>Motivo del cambio</Label><TextArea value={ed.motivo} onInput={(e: any) => setEd({ ...ed, motivo: e.target.value })} /></div>
            <MensajeError error={err} />
          </div>
        )}
      </Dialog>
    </DynamicPage>
  );
}
