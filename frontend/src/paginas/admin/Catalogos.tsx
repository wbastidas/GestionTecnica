// Catálogos con vigencia (estructuras, materiales, actividades, tipos de incidente, pérdidas INEN). Importación desde Excel.
import { Button, CheckBox, DynamicPage, DynamicPageTitle, Label, MessageStrip, Option, Select, Title } from '@ui5/webcomponents-react';
import { useRef, useState } from 'react';
import { MensajeError, Tabla, useAviso } from '../../componentes/Comunes';
import { api } from '../../lib/api';
import { etiqueta, fecha } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

const TIPOS: Record<string, string> = { estructuras: 'Estructuras', materiales: 'Materiales', actividades: 'Actividades del reporte diario', 'tipos-incidente': 'Tipos de incidente', 'perdidas-inen': 'Pérdidas máximas NTE INEN 2114/2115' };
const OCULTAS = new Set(['id']);

export default function Catalogos() {
  const aviso = useAviso();
  const { tiene } = useSesion();
  const [tipo, setTipo] = useState('estructuras');
  const [vigentes, setVigentes] = useState(true);
  const { datos, error, cargando, recargar } = useDatos<any[]>(`/catalogos/${tipo}?solo_vigentes=${vigentes}`);
  const [cerrar, setCerrar] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const [res, setRes] = useState<any>(null);
  const entrada = useRef<HTMLInputElement>(null);
  const columnas = Object.keys(datos?.[0] ?? {}).filter((k) => !OCULTAS.has(k)).map((k) => ({
    Header: etiqueta(k), accessor: k, minWidth: k === 'descripcion' || k === 'nombre' ? 240 : 110,
    Cell: ({ value }: any) => (Array.isArray(value) ? value.join(', ') : typeof value === 'boolean' ? (value ? 'Sí' : 'No')
      : k.startsWith('vigente') ? fecha(value) : value === null || value === undefined ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value)),
  }));

  const importar = async (archivo?: File) => {
    if (!archivo) return;
    setErr(null); setRes(null);
    const fd = new FormData();
    fd.append('archivo', archivo);
    try {
      const r = await api(`/admin/catalogos/${tipo}/importar?cerrar_ausentes=${cerrar}`, { formulario: fd });
      setRes(r); aviso('Catálogo importado'); void recargar();
    } catch (e) { setErr(e as Error); } finally { if (entrada.current) entrada.current.value = ''; }
  };

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Catálogos</Title>}
      subheading={<span>Los registros no se borran: se cierran con fecha de fin de vigencia para conservar el historial.</span>}
      actionsBar={tiene('admin.catalogos') ? <Button icon="upload" design="Emphasized" onClick={() => entrada.current?.click()}>Importar Excel</Button> : undefined} />}>
      <input ref={entrada} type="file" hidden accept=".xlsx" onChange={(e) => void importar(e.target.files?.[0])} />
      <div className="barra-filtros">
        <div className="campo"><Label>Catálogo</Label>
          <Select onChange={(e: any) => setTipo(e.detail.selectedOption.value)}>
            {Object.entries(TIPOS).map(([k, v]) => <Option key={k} value={k} selected={tipo === k}>{v}</Option>)}
          </Select></div>
        <div className="campo"><Label>Mostrar</Label><CheckBox text="Solo vigentes" checked={vigentes} onChange={(e: any) => setVigentes(e.target.checked)} /></div>
        {tiene('admin.catalogos') && <div className="campo"><Label>Al importar</Label><CheckBox text="Cerrar los que no estén en el archivo" checked={cerrar} onChange={(e: any) => setCerrar(e.target.checked)} /></div>}
      </div>
      <MessageStrip hideCloseButton style={{ marginBottom: 8 }}>
        Formato: hoja de Excel con los nombres de columna en la fila 1 (al menos <b>codigo</b>). La importación es todo o nada: si una fila tiene errores, no se guarda ninguna.
      </MessageStrip>
      {res && <MessageStrip design="Positive" style={{ marginBottom: 8 }} onClose={() => setRes(null)}>Creados: {res.creados} · Actualizados: {res.actualizados} · Cerrados: {res.cerrados}</MessageStrip>}
      <MensajeError error={error ?? err} />
      <Tabla cargando={cargando} datos={datos} filas={18} columnas={columnas} />
    </DynamicPage>
  );
}
