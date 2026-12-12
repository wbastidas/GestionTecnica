// List Report de transformadores.
import { Button, DynamicPage, DynamicPageTitle, Input, Label, Option, Select, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Estado, MensajeError, Tabla } from '../../componentes/Comunes';
import { qs } from '../../lib/api';
import { numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

export const ESTADOS_TRAFO = ['RECIBIDO', 'DISPONIBLE', 'RESERVADO', 'INSTALADO', 'RETIRADO', 'EN_TALLER', 'BAJA', 'HURTADO', 'SINIESTRADO'];

export default function Lista() {
  const nav = useNavigate();
  const { usuario, tiene } = useSesion();
  const [sp, setSp] = useSearchParams();
  const [q, setQ] = useState(sp.get('q') ?? '');
  const filtros = { q: sp.get('q'), estado: sp.get('estado'), zona_id: sp.get('zona_id'), pagina: sp.get('pagina') ?? 1, tam: 100 };
  const { datos, error, cargando } = useDatos<any>('/transformadores' + qs(filtros));
  const fijar = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    n.delete('pagina');
    setSp(n);
  };

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Transformadores</Title>}
      subheading={<span>{datos ? `${numero(datos.total)} equipos` : ''}</span>}
      actionsBar={tiene('trafo.ingreso') ? <Button design="Emphasized" icon="add" onClick={() => nav('/transformadores/ingreso')}>Ingreso a bodega</Button> : undefined} />}>
      <div className="barra-filtros">
        <div className="campo">
          <Label>Buscar (serie, código SIG, patrimonial o placa)</Label>
          <Input value={q} onInput={(e: any) => setQ(e.target.value)} onChange={() => fijar('q', q)} showClearIcon icon={<ui5-icon name="search" />} />
        </div>
        <div className="campo">
          <Label>Estado</Label>
          <Select onChange={(e: any) => fijar('estado', e.detail.selectedOption.value)}>
            <Option value="">Todos</Option>
            {ESTADOS_TRAFO.map((s) => <Option key={s} value={s} selected={sp.get('estado') === s}>{s.replace('_', ' ')}</Option>)}
          </Select>
        </div>
        <div className="campo">
          <Label>Zona</Label>
          <Select onChange={(e: any) => fijar('zona_id', e.detail.selectedOption.value)}>
            <Option value="">Todas</Option>
            {usuario?.ambito.zonas.map((z) => <Option key={z.id} value={String(z.id)} selected={sp.get('zona_id') === String(z.id)}>{z.nombre}</Option>)}
          </Select>
        </div>
      </div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos?.items} filas={20} alClic={(f) => nav(`/transformadores/${f.id}`)} columnas={[
        { Header: 'Serie', accessor: 'serie', minWidth: 140 },
        { Header: 'Código SIG', accessor: 'codigo_sig' },
        { Header: 'kVA', accessor: 'potencia_kva', hAlign: 'End', width: 80 },
        { Header: 'Fases', accessor: 'fases', hAlign: 'Center', width: 70 },
        { Header: 'Tipo', accessor: 'tipo' },
        { Header: 'Fabricante', accessor: 'fabricante' },
        { Header: 'Punto', accessor: 'punto.codigo' },
        { Header: 'Estado', accessor: 'estado', Cell: ({ value }) => <Estado valor={value} /> },
      ]} />
      {datos && datos.total > datos.tam && (
        <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 8 }}>
          <Button disabled={datos.pagina <= 1} onClick={() => fijar('pagina', String(datos.pagina - 1))}>Anterior</Button>
          <span style={{ alignSelf: 'center' }}>Página {datos.pagina} de {Math.ceil(datos.total / datos.tam)}</span>
          <Button disabled={datos.pagina * datos.tam >= datos.total} onClick={() => fijar('pagina', String(datos.pagina + 1))}>Siguiente</Button>
        </div>
      )}
    </DynamicPage>
  );
}
