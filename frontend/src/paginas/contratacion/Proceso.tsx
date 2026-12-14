// Ficha del proceso de contratación: etapas, documentos habilitantes, cronograma, reclamos y cierre.
import {
  Bar, Button, DatePicker, Dialog, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, Option, ProgressIndicator, Select,
  TextArea, Title, Toolbar, ToolbarButton,
} from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Campo, Cargando, DialogoAccion, Estado, MensajeError, Rejilla, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import { api, post, put } from '../../lib/api';
import { fecha, fechaHora, hoyLocal, numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';
import { dolares, ESTADOS_PROCESO } from './Procesos';

const ESTADO_DOC: Record<string, string> = { PENDIENTE: 'Pendiente', CARGADO: 'Por revisar', APROBADO: 'Aprobado', OBSERVADO: 'Observado', NO_APLICA: 'No aplica' };
const ESTADO_ETAPA: Record<string, string> = { PENDIENTE: 'Pendiente', EN_CURSO: 'En curso', COMPLETADA: 'Completada' };
const DISENO_DOC: Record<string, string> = { PENDIENTE: 'PENDIENTE', CARGADO: 'ENVIADO', APROBADO: 'APROBADO', OBSERVADO: 'DEVUELTO', NO_APLICA: 'BAJA' };

async function subir(archivo: File): Promise<number> {
  const fd = new FormData();
  fd.append('archivo', archivo);
  fd.append('bucket', 'documentos');
  return (await api<{ id: number }>('/archivos', { formulario: fd })).id;
}

export default function Proceso() {
  const { id } = useParams();
  const aviso = useAviso();
  const { usuario, tiene } = useSesion();
  const { datos: p, error, recargar } = useDatos<any>(`/contratacion/procesos/${id}`);
  const [err, setErr] = useState<Error | null>(null);
  const [carga, setCarga] = useState<any>(null);
  const [archivo, setArchivo] = useState<File | null>(null);
  const [revision, setRevision] = useState<{ doc: any; decision: string } | null>(null);
  const [noAplica, setNoAplica] = useState<any>(null);
  const [cronograma, setCronograma] = useState<Record<string, string> | null>(null);
  const [reclamo, setReclamo] = useState(false);
  const [cierre, setCierre] = useState<any>(null);
  const [ocupado, setOcupado] = useState(false);
  if (error) return <MensajeError error={error} />;
  if (!p) return <Cargando activo />;
  const abierto = ['EN_PREPARACION', 'EN_CURSO'].includes(p.estado);
  const gestiona = abierto && tiene('contratos.gestionar');
  const revisa = abierto && tiene('contratos.revisar');
  const etapas: any[] = p.etapas ?? [];
  const actual = etapas.find((e) => e.codigo === p.etapa_actual);
  const ultima = etapas.length > 0 && etapas[etapas.length - 1].codigo === p.etapa_actual;
  const pendientesActual = (actual?.documentos ?? []).filter((d: any) => d.obligatorio && !['APROBADO', 'NO_APLICA'].includes(d.estado));
  const accion = async (fn: () => Promise<unknown>, msj: string) => {
    setErr(null);
    setOcupado(true);
    try { await fn(); aviso(msj); await recargar(); return true; } catch (e) { setErr(e as Error); return false; } finally { setOcupado(false); }
  };
  const resultados = p.fase === 'PREPARATORIA' ? ['ARCHIVADO'] : ['ADJUDICADO', 'DESIERTO', 'CANCELADO'];

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>{p.codigo}</Title>}
      subheading={<span><b>{p.objeto}</b><br />{p.procedimiento_nombre} · {p.tipo_objeto_nombre} · {dolares(p.presupuesto_referencial)} · <Estado valor={p.estado} texto={ESTADOS_PROCESO[p.estado]} /></span>}
      actionsBar={<Toolbar design="Transparent">
        {gestiona && !ultima && <ToolbarButton design="Emphasized" icon="process" text="Completar etapa y avanzar" disabled={ocupado || pendientesActual.length > 0}
          tooltip={pendientesActual.length ? `Faltan ${pendientesActual.length} documentos aprobados` : undefined}
          onClick={() => void accion(() => post(`/contratacion/procesos/${p.id}/avanzar`), 'Etapa completada')} />}
        {gestiona && <ToolbarButton icon="calendar" text="Cronograma" onClick={() => setCronograma(Object.fromEntries(etapas.map((e) => [e.codigo, e.fecha_limite ?? ''])))} />}
        {gestiona && <ToolbarButton icon="warning2" text={p.reclamo_activo ? 'Levantar reclamo' : 'Registrar reclamo'} onClick={() => p.reclamo_activo
          ? void accion(() => post(`/contratacion/procesos/${p.id}/reclamo`, { activo: false }), 'Reclamo levantado') : setReclamo(true)} />}
        {gestiona && <ToolbarButton icon="decision" text={p.fase === 'PREPARATORIA' ? 'Archivar' : 'Registrar resultado'}
          onClick={() => setCierre({ resultado: resultados[0], motivo: '', adjudicatario_nombre: '', adjudicatario_ruc: '', monto_adjudicado: '' })} />}
      </Toolbar>} />}>
      <MensajeError error={err} />
      {(p.alertas ?? []).map((a: any, i: number) => (
        <MessageStrip key={i} design={a.severidad === 'ALTA' ? 'Negative' : a.severidad === 'MEDIA' ? 'Critical' : 'Information'} hideCloseButton style={{ marginBottom: 6 }}>
          {a.mensaje}
        </MessageStrip>
      ))}
      <Seccion titulo="Datos generales">
        <Rejilla>
          <Campo etiqueta="Avance documental"><ProgressIndicator value={Number(p.avance) || 0} displayValue={`${numero(p.avance)} %`} style={{ width: '12rem' }} /></Campo>
          <Campo etiqueta="Fase / etapa">{p.fase === 'PREPARATORIA' ? 'Preparatoria' : 'Precontractual'} · {actual?.nombre ?? '—'}</Campo>
          <Campo etiqueta="Base legal">{p.procedimiento_base}</Campo>
          {p.categoria_nombre && <Campo etiqueta="Categoría régimen especial">{p.categoria_especial}. {p.categoria_nombre}</Campo>}
          <Campo etiqueta="CPC">{p.cpc}</Campo>
          <Campo etiqueta="Código en el Portal">{p.codigo_portal}</Campo>
          <Campo etiqueta="Unidad requirente">{p.unidad_requirente}</Campo>
          <Campo etiqueta="Responsable">{p.responsable}</Campo>
          <Campo etiqueta="Creado">{fechaHora(p.creado_en)}</Campo>
          {p.reclamo_activo && <Campo etiqueta="Reclamo / supervisión">{p.reclamo_detalle}</Campo>}
          {p.estado === 'ADJUDICADO' && <>
            <Campo etiqueta="Adjudicatario">{p.adjudicatario_nombre} · RUC {p.adjudicatario_ruc}</Campo>
            <Campo etiqueta="Monto adjudicado">{dolares(p.monto_adjudicado)}</Campo>
          </>}
          {p.fecha_cierre && <Campo etiqueta="Fecha de cierre">{fecha(p.fecha_cierre)}</Campo>}
          {p.motivo_cierre && <Campo etiqueta="Motivo">{p.motivo_cierre}</Campo>}
          {p.resolucion_cierre_url && <Campo etiqueta="Resolución"><a href={p.resolucion_cierre_url} target="_blank" rel="noreferrer">Abrir</a></Campo>}
        </Rejilla>
        {p.procedimiento_nota && <p style={{ fontSize: '0.8125rem', color: 'var(--sapContent_LabelColor)' }}>{p.procedimiento_nota}</p>}
      </Seccion>

      {etapas.map((e) => (
        <Seccion key={e.codigo} titulo={`${e.orden}. ${e.nombre}${e.codigo === p.etapa_actual && abierto ? ' (etapa actual)' : ''}`}
          acciones={<span style={{ fontSize: '0.8125rem' }}>
            <Estado valor={e.estado === 'COMPLETADA' ? 'APROBADO' : e.estado === 'EN_CURSO' ? 'ENVIADO' : 'PENDIENTE'} texto={ESTADO_ETAPA[e.estado]} />
            {e.fecha_limite && <span style={{ marginLeft: 8, color: e.vencida ? 'var(--sapNegativeTextColor)' : undefined }}>
              Límite {fecha(e.fecha_limite)}{e.vencida ? ' ⚠ vencida' : ''}</span>}
            <span style={{ marginLeft: 8 }}>{numero(e.avance)} %</span>
          </span>}>
          <div style={{ fontSize: '0.75rem', color: 'var(--sapContent_LabelColor)', marginBottom: 4 }}>{e.base_legal}</div>
          <Tabla filas={8} altoFila={56} datos={e.documentos} sinDatos="Sin documentos en esta etapa" columnas={[
            { Header: 'Documento', accessor: 'nombre', minWidth: 340, Cell: ({ row }) => <span title={row.original.nombre} style={{ whiteSpace: 'normal', lineHeight: 1.2 }}>{row.original.nombre}{row.original.obligatorio || row.original.nombre.includes('(si ') ? '' : ' (opcional)'}
              <br /><small style={{ color: 'var(--sapContent_LabelColor)' }}>{row.original.base_legal}</small></span> },
            { Header: 'Estado', accessor: 'estado', width: 115, Cell: ({ value }) => <Estado valor={DISENO_DOC[value]} texto={ESTADO_DOC[value]} /> },
            { Header: 'Referencia', accessor: 'referencia', width: 190, Cell: ({ row }) => <span>
              {row.original.referencia ?? ''}{row.original.fecha_documento ? ` · ${fecha(row.original.fecha_documento)}` : ''}
              {row.original.archivo_url && <> · <a href={row.original.archivo_url} target="_blank" rel="noreferrer">{row.original.archivo_nombre ?? 'Archivo'}</a></>}
            </span> },
            { Header: 'Cargó / revisó', accessor: 'cargado_por_nombre', width: 190, Cell: ({ row }) => <span>
              {row.original.cargado_por_nombre ?? ''}{row.original.revisado_por_nombre ? ` / ${row.original.revisado_por_nombre}` : ''}
              {(row.original.comentario_revision || (row.original.estado === 'NO_APLICA' && row.original.observacion)) &&
                <><br /><small>{row.original.comentario_revision ?? row.original.observacion}</small></>}
            </span> },
            { Header: 'Acciones', accessor: 'id', width: 290, Cell: ({ row }) => {
              const d = row.original;
              return <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {gestiona && ['PENDIENTE', 'OBSERVADO', 'CARGADO'].includes(d.estado) &&
                  <Button design="Transparent" icon="upload" onClick={() => { setArchivo(null); setCarga({ doc: d, referencia: d.referencia ?? '', fecha_documento: d.fecha_documento ?? '', observacion: '' }); }}>
                    {d.estado === 'PENDIENTE' ? 'Cargar' : 'Reemplazar'}</Button>}
                {revisa && d.estado === 'CARGADO' && d.cargado_por !== usuario?.id && <>
                  <Button design="Positive" icon="accept" onClick={() => setRevision({ doc: d, decision: 'APROBADO' })}>Aprobar</Button>
                  <Button design="Negative" icon="decline" onClick={() => setRevision({ doc: d, decision: 'OBSERVADO' })}>Observar</Button></>}
                {gestiona && !d.obligatorio && !['APROBADO', 'NO_APLICA'].includes(d.estado) &&
                  <Button design="Transparent" icon="sys-cancel" onClick={() => setNoAplica(d)}>No aplica</Button>}
              </span>;
            } },
          ]} />
        </Seccion>
      ))}

      <Dialog open={!!carga} headerText={`Cargar: ${carga?.doc.nombre ?? ''}`} onClose={() => setCarga(null)} style={{ width: 'min(34rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<>
          <Button design="Emphasized" disabled={ocupado || !archivo} onClick={async () => {
            const ok = await accion(async () => {
              const archivo_id = await subir(archivo!);
              await post(`/contratacion/procesos/${p.id}/documentos/${carga.doc.id}`, { archivo_id, referencia: carga.referencia || undefined,
                fecha_documento: carga.fecha_documento || undefined, observacion: carga.observacion || undefined });
            }, 'Documento cargado; queda por revisar');
            if (ok) setCarga(null);
          }}>Cargar</Button>
          <Button design="Transparent" onClick={() => setCarga(null)}>Cancelar</Button></>} />}>
        {carga && <div className="formulario">
          <div className="campo ancho"><Label required>Archivo (PDF o imagen)</Label>
            <input type="file" accept="application/pdf,image/*" onChange={(e) => setArchivo(e.target.files?.[0] ?? null)} /></div>
          <div className="campo"><Label>Número / referencia</Label><Input value={carga.referencia} onInput={(e: any) => setCarga({ ...carga, referencia: e.target.value })} placeholder="Memorando, resolución…" /></div>
          <div className="campo"><Label>Fecha del documento</Label><DatePicker valueFormat="yyyy-MM-dd" displayFormat="dd/MM/yyyy" value={carga.fecha_documento} maxDate={hoyLocal()} onChange={(e: any) => setCarga({ ...carga, fecha_documento: e.target.value })} /></div>
          <div className="campo ancho"><Label>Observación</Label><TextArea value={carga.observacion} onInput={(e: any) => setCarga({ ...carga, observacion: e.target.value })} /></div>
          <div className="campo ancho"><small>Otra persona con rol de contratación revisa y aprueba el documento (segregación de funciones).</small></div>
        </div>}
        <MensajeError error={err} />
      </Dialog>

      <DialogoAccion abierto={!!revision} titulo={revision?.decision === 'APROBADO' ? 'Aprobar documento' : 'Observar documento'}
        texto={revision?.doc.nombre} comentario={revision?.decision === 'APROBADO' ? 'Comentario (opcional)' : 'Qué debe corregirse'}
        obligatorio={revision?.decision === 'OBSERVADO'} diseno={revision?.decision === 'APROBADO' ? 'Positive' : 'Negative'}
        alCerrar={() => setRevision(null)} alConfirmar={async (c) => {
          await post(`/contratacion/procesos/${p.id}/documentos/${revision!.doc.id}/revision`, { decision: revision!.decision, comentario: c || undefined });
          aviso('Revisión registrada');
          void recargar();
        }} />

      <DialogoAccion abierto={!!noAplica} titulo="Documento no aplicable" texto={noAplica?.nombre} comentario="Motivo" obligatorio
        alCerrar={() => setNoAplica(null)} alConfirmar={async (c) => {
          await post(`/contratacion/procesos/${p.id}/documentos/${noAplica.id}/no-aplica`, { motivo: c });
          aviso('Registrado');
          void recargar();
        }} />

      <DialogoAccion abierto={reclamo} titulo="Reclamo o supervisión del SERCOP" comentario="Detalle (quién, qué y fecha de notificación)" obligatorio
        texto="Mientras esté activo no se puede adjudicar (RG 111)." alCerrar={() => setReclamo(false)} alConfirmar={async (c) => {
          await post(`/contratacion/procesos/${p.id}/reclamo`, { activo: true, detalle: c });
          aviso('Reclamo registrado');
          void recargar();
        }} />

      <Dialog open={!!cronograma} headerText="Cronograma: fechas límite de las etapas" onClose={() => setCronograma(null)} style={{ width: 'min(34rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<>
          <Button design="Emphasized" disabled={ocupado} onClick={async () => {
            const fechas = Object.fromEntries(Object.entries(cronograma ?? {}).map(([k, v]) => [k, v || null]));
            if (await accion(() => put(`/contratacion/procesos/${p.id}/cronograma`, { fechas }), 'Cronograma guardado')) setCronograma(null);
          }}>Guardar</Button>
          <Button design="Transparent" onClick={() => setCronograma(null)}>Cancelar</Button></>} />}>
        <p style={{ marginTop: 0 }}>Después de la etapa de preguntas el cronograma precontractual ya no se modifica (RG 97).</p>
        {cronograma && <div className="formulario">
          {etapas.map((e) => <div className="campo" key={e.codigo}><Label>{e.orden}. {e.nombre}</Label>
            <DatePicker valueFormat="yyyy-MM-dd" displayFormat="dd/MM/yyyy" disabled={e.estado === 'COMPLETADA'} value={cronograma[e.codigo] ?? ''}
              onChange={(ev: any) => setCronograma({ ...cronograma, [e.codigo]: ev.target.value })} /></div>)}
        </div>}
        <MensajeError error={err} />
      </Dialog>

      <Dialog open={!!cierre} headerText="Resultado del proceso" onClose={() => setCierre(null)} style={{ width: 'min(36rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<>
          <Button design="Emphasized" disabled={ocupado} onClick={async () => {
            const ok = await accion(async () => {
              const cuerpo: any = { resultado: cierre.resultado, motivo: cierre.motivo || undefined };
              if (cierre.resultado === 'ADJUDICADO') Object.assign(cuerpo, { adjudicatario_nombre: cierre.adjudicatario_nombre,
                adjudicatario_ruc: cierre.adjudicatario_ruc, monto_adjudicado: cierre.monto_adjudicado === '' ? undefined : Number(cierre.monto_adjudicado) });
              if (['DESIERTO', 'CANCELADO'].includes(cierre.resultado) && cierre.archivo) cuerpo.resolucion_archivo_id = await subir(cierre.archivo);
              await post(`/contratacion/procesos/${p.id}/cierre`, cuerpo);
            }, 'Resultado registrado');
            if (ok) setCierre(null);
          }}>Registrar</Button>
          <Button design="Transparent" onClick={() => setCierre(null)}>Cancelar</Button></>} />}>
        {cierre && <div className="formulario">
          <div className="campo"><Label required>Resultado</Label>
            <Select onChange={(e: any) => setCierre({ ...cierre, resultado: e.detail.selectedOption.value })}>
              {resultados.map((r) => <Option key={r} value={r} selected={cierre.resultado === r}>{ESTADOS_PROCESO[r]}</Option>)}
            </Select></div>
          {cierre.resultado === 'ADJUDICADO' && <>
            <div className="campo ancho"><small>Requiere todos los documentos obligatorios aprobados, estar en la última etapa y sin reclamo en curso (LOSNCP 30; RG 111).</small></div>
            <div className="campo"><Label required>Adjudicatario</Label><Input value={cierre.adjudicatario_nombre} onInput={(e: any) => setCierre({ ...cierre, adjudicatario_nombre: e.target.value })} /></div>
            <div className="campo"><Label required>RUC (13 dígitos)</Label><Input value={cierre.adjudicatario_ruc} maxlength={13} onInput={(e: any) => setCierre({ ...cierre, adjudicatario_ruc: e.target.value })} /></div>
            <div className="campo"><Label required>Monto adjudicado (USD, sin IVA)</Label><Input type="Number" value={cierre.monto_adjudicado} onInput={(e: any) => setCierre({ ...cierre, monto_adjudicado: e.target.value })} /></div>
          </>}
          {['DESIERTO', 'CANCELADO'].includes(cierre.resultado) && <>
            <div className="campo ancho"><small>{cierre.resultado === 'CANCELADO' ? 'La cancelación solo procede antes de la presentación de ofertas (LOSNCP 32).' : 'Causales del LOSNCP 31.'} Adjunte la resolución motivada.</small></div>
            <div className="campo ancho"><Label required>Resolución (PDF)</Label>
              <input type="file" accept="application/pdf,image/*" onChange={(e) => setCierre({ ...cierre, archivo: e.target.files?.[0] ?? null })} /></div>
          </>}
          {cierre.resultado !== 'ADJUDICADO' && <div className="campo ancho"><Label required>Motivación</Label>
            <TextArea rows={3} value={cierre.motivo} onInput={(e: any) => setCierre({ ...cierre, motivo: e.target.value })} /></div>}
        </div>}
        <MensajeError error={err} />
      </Dialog>
    </DynamicPage>
  );
}
