import { DynamicPage, DynamicPageTitle, Input, Label, Option, Select, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { MensajeError, Tabla } from '../../componentes/Comunes';
import { qs } from '../../lib/api';
import { etiqueta, fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';

export default function OTs() {
  const [q, setQ] = useState('');
  const [f, setF] = useState<any>({});
  const { datos, error, cargando } = useDatos<any>('/ot' + qs({ ...f, tam: 200 }));
  const cuadrillas = useDatos<any[]>('/cuadrillas');
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Órdenes de trabajo</Title>} subheading={<span>Copia local de solo lectura del sistema de OT</span>} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Buscar</Label><Input value={q} onInput={(e: any) => setQ(e.target.value)} onChange={() => setF({ ...f, q })} showClearIcon /></div>
        <div className="campo"><Label>Cuadrilla</Label>
          <Select onChange={(e: any) => setF({ ...f, cuadrilla_id: e.detail.selectedOption.value })}>
            <Option value="">Todas</Option>{(cuadrillas.datos ?? []).map((c) => <Option key={c.id} value={String(c.id)}>{c.codigo} · {c.nombre}</Option>)}</Select></div>
        <div className="campo"><Label>Área</Label>
          <Select onChange={(e: any) => setF({ ...f, area: e.detail.selectedOption.value })}>
            <Option value="">Todas</Option>{['DISTRIBUCION', 'COMERCIAL'].map((a) => <Option key={a} value={a}>{etiqueta(a)}</Option>)}</Select></div>
      </div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos?.items} filas={20} columnas={[
        { Header: 'OT', accessor: 'id_origen' },
        { Header: 'Asignada', accessor: 'fecha_asignacion', Cell: ({ value }) => fechaHora(value) },
        { Header: 'Tipo', accessor: 'tipo', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Área', accessor: 'area', Cell: ({ value }) => etiqueta(value) },
        { Header: 'Descripción', accessor: 'descripcion', minWidth: 250 },
        { Header: 'Dirección', accessor: 'direccion', minWidth: 180 },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => etiqueta(value) },
      ]} />
    </DynamicPage>
  );
}
