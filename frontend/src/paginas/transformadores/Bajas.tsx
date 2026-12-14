// Solicitudes de baja: aprobación del jefe y luego del director (personas distintas).
import { Button, DynamicPage, DynamicPageTitle, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DialogoAccion, Estado, MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export default function Bajas() {
  const nav = useNavigate();
  const aviso = useAviso();
  const { tiene } = useSesion();
  const { datos, error, cargando, recargar } = useDatos<any[]>('/transformadores/bajas');
  const [sel, setSel] = useState<{ s: any; decision: string } | null>(null);
  const puede = (s: any) => (s.estado === 'PENDIENTE_JEFE' && tiene('trafo.baja_jefe')) || (s.estado === 'PENDIENTE_DIRECTOR' && tiene('trafo.baja_director'));
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Solicitudes de baja</Title>} />}>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos} alClic={(s) => nav(`/transformadores/${s.transformador_id}`)} columnas={[
        { Header: 'Fecha', accessor: 'solicitado_en', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Serie', accessor: 'serie' },
        { Header: 'kVA', accessor: 'potencia_kva', hAlign: 'End' },
        { Header: 'Motivo', accessor: 'motivo', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
        { Header: 'Aprobaciones', accessor: 'aprobaciones', Cell: ({ value }) => (value ?? []).map((a: any) => `${a.nivel}: ${etiqueta(a.decision)}`).join(' · ') || '—' },
        { Header: '', accessor: 'id', width: 230, Cell: ({ row }) => puede(row.original) ? (
          <div style={{ display: 'flex', gap: 4 }}>
            <Button design="Positive" onClick={(e) => { e.stopPropagation(); setSel({ s: row.original, decision: 'APROBADO' }); }}>Aprobar</Button>
            <Button design="Negative" onClick={(e) => { e.stopPropagation(); setSel({ s: row.original, decision: 'RECHAZADO' }); }}>Rechazar</Button>
          </div>) : null },
      ]} />
      <DialogoAccion abierto={!!sel} titulo={sel?.decision === 'APROBADO' ? 'Aprobar baja' : 'Rechazar baja'} comentario="Comentario"
        obligatorio={sel?.decision === 'RECHAZADO'} texto={sel ? `Transformador ${sel.s.serie}` : ''} alCerrar={() => setSel(null)}
        alConfirmar={async (c) => {
          await post(`/transformadores/bajas/${sel!.s.id}/decision`, { decision: sel!.decision, comentario: c || undefined });
          aviso('Decisión registrada');
          void recargar();
        }} />
    </DynamicPage>
  );
}
