// Worklist del jefe: movimientos de transformadores por revisar.
import { Button, DynamicPage, DynamicPageTitle, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DialogoAccion, MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';

export default function Movimientos() {
  const nav = useNavigate();
  const aviso = useAviso();
  const { datos, error, cargando, recargar } = useDatos<any[]>('/transformadores/movimientos-pendientes');
  const [sel, setSel] = useState<{ ev: any; decision: string } | null>(null);
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Movimientos por revisar</Title>} subheading={<span>{datos?.length ?? 0} pendientes</span>} />}>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos} filas={18} columnas={[
        { Header: 'Fecha', accessor: 'fecha', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Movimiento', accessor: 'tipo', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Serie', accessor: 'serie' },
        { Header: 'Estado', accessor: 'estado_nuevo', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Registrado por', accessor: 'registrado_por_nombre' },
        { Header: 'Observación', accessor: 'observacion', minWidth: 200 },
        { Header: 'Acciones', accessor: 'id', width: 270, Cell: ({ row }) => (
          <div style={{ display: 'flex', gap: 4 }}>
            <Button design="Transparent" icon="detail-view" tooltip="Ver transformador" onClick={(e) => { e.stopPropagation(); nav(`/transformadores/${row.original.transformador_id}`); }} />
            <Button design="Positive" onClick={(e) => { e.stopPropagation(); setSel({ ev: row.original, decision: 'APROBADO' }); }}>Conforme</Button>
            <Button design="Negative" onClick={(e) => { e.stopPropagation(); setSel({ ev: row.original, decision: 'RECHAZADO' }); }}>Observar</Button>
          </div>) },
      ]} />
      <DialogoAccion abierto={!!sel} titulo={sel?.decision === 'APROBADO' ? 'Movimiento conforme' : 'Observar movimiento'}
        texto={sel ? `${etiqueta(sel.ev.tipo)} del transformador ${sel.ev.serie}` : ''} comentario="Comentario"
        obligatorio={sel?.decision !== 'APROBADO'} diseno={sel?.decision === 'APROBADO' ? 'Positive' : 'Negative'}
        alCerrar={() => setSel(null)}
        alConfirmar={async (comentario) => {
          await post(`/transformadores/eventos/${sel!.ev.id}/revision`, { decision: sel!.decision, comentario: comentario || undefined });
          aviso('Revisión registrada');
          void recargar();
        }} />
    </DynamicPage>
  );
}
