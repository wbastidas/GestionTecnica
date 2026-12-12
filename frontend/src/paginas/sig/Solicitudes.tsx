// Bandeja del Área SIG: correcciones solicitadas (el sistema nunca escribe en el SIG).
import { Button, DynamicPage, DynamicPageTitle, Label, MessageStrip, Option, Select, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { DialogoAccion, Estado, MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { post } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export default function Solicitudes() {
  const aviso = useAviso();
  const { tiene } = useSesion();
  const [estado, setEstado] = useState('PENDIENTE');
  const { datos, error, cargando, recargar } = useDatos<any[]>(`/sig/solicitudes?estado=${estado}`);
  const [sel, setSel] = useState<{ s: any; estado: string } | null>(null);
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Solicitudes de corrección al Área SIG</Title>} />}>
      <MessageStrip hideCloseButton style={{ marginBottom: 8 }}>El SIG es de solo lectura para este sistema: el Área SIG corrige en su herramienta y marca la solicitud como atendida; la próxima verificación lo confirma.</MessageStrip>
      <div className="barra-filtros"><div className="campo"><Label>Estado</Label>
        <Select onChange={(e: any) => setEstado(e.detail.selectedOption.value)}>
          {['PENDIENTE', 'ATENDIDA', 'RECHAZADA'].map((s) => <Option key={s} value={s} selected={s === estado}>{etiqueta(s)}</Option>)}</Select></div></div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos} columnas={[
        { Header: 'Creada', accessor: 'creada_en', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Código SIG', accessor: 'codigo_sig' },
        { Header: 'Acción', accessor: 'accion', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Descripción', accessor: 'descripcion', minWidth: 280 },
        { Header: 'Datos propuestos', accessor: 'datos_propuestos', Cell: ({ value }) => value ? Object.entries(value).map(([k, v]) => `${k}: ${v}`).join('; ') : '—' },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
        { Header: '', accessor: 'id', width: 220, Cell: ({ row }) => row.original.estado === 'PENDIENTE' && tiene('sig.solicitudes') ? (
          <div style={{ display: 'flex', gap: 4 }}>
            <Button design="Positive" onClick={() => setSel({ s: row.original, estado: 'ATENDIDA' })}>Atendida</Button>
            <Button design="Negative" onClick={() => setSel({ s: row.original, estado: 'RECHAZADA' })}>Rechazar</Button>
          </div>) : row.original.comentario ?? null },
      ]} />
      <DialogoAccion abierto={!!sel} titulo={sel?.estado === 'ATENDIDA' ? 'Marcar como atendida' : 'Rechazar solicitud'} comentario="Comentario" obligatorio
        alCerrar={() => setSel(null)} alConfirmar={async (c) => {
          await post(`/sig/solicitudes/${sel!.s.id}/atender`, { estado: sel!.estado, comentario: c });
          aviso('Solicitud actualizada');
          void recargar();
        }} />
    </DynamicPage>
  );
}
