// Tablero de contratación pública: procesos por estado y procedimiento, vencimientos y montos.
import { DynamicPage, DynamicPageTitle, Input, Label, Title } from '@ui5/webcomponents-react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Barras, Campo, MensajeError, Rejilla, Seccion, Tabla } from '../../componentes/Comunes';
import { qs } from '../../lib/api';
import { numero } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { dolares, ESTADOS_PROCESO } from './Procesos';

export default function Tablero() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const { datos: t, error } = useDatos<any>('/contratacion/tablero' + qs({ anio: sp.get('anio') }));
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Tablero de contratación{t ? ` ${t.anio}` : ''}</Title>} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Año</Label><Input type="Number" style={{ width: '7rem' }} value={sp.get('anio') ?? ''}
          placeholder={t ? String(t.anio) : ''} onChange={(e: any) => setSp(e.target.value ? { anio: e.target.value } : {})} /></div>
      </div>
      <MensajeError error={error} />
      {t && <>
        <Seccion titulo="Resumen">
          <Rejilla>
            <Campo etiqueta="Procesos del año">{t.total}</Campo>
            <Campo etiqueta="En curso"><a href="#" onClick={(e) => { e.preventDefault(); nav('/contratacion'); }}>{t.abiertos}</a></Campo>
            <Campo etiqueta="Con etapa vencida"><a href="#" onClick={(e) => { e.preventDefault(); nav('/contratacion?vencidos=true'); }}>{t.vencidos}</a></Campo>
            <Campo etiqueta="Documentos por revisar">{t.por_revisar}</Campo>
            <Campo etiqueta="Avance promedio (en curso)">{t.avance_promedio === null ? '—' : `${numero(t.avance_promedio)} %`}</Campo>
            <Campo etiqueta="Presupuesto en curso">{dolares(t.presupuesto_en_curso)}</Campo>
            <Campo etiqueta="Monto adjudicado">{dolares(t.monto_adjudicado)}</Campo>
          </Rejilla>
        </Seccion>
        <div className="lado-a-lado">
          <Seccion titulo="Por estado">
            <Barras datos={Object.keys(ESTADOS_PROCESO).map((k) => ({ etiqueta: ESTADOS_PROCESO[k], clave: k, valor: t.por_estado[k] ?? 0 }))}
              colores={{ EN_PREPARACION: '#5d9bd5', EN_CURSO: '#e76500', ADJUDICADO: '#36a41d', DESIERTO: '#8396a8', CANCELADO: '#d20a0a', ARCHIVADO: '#8396a8' }} />
          </Seccion>
          <Seccion titulo="Por procedimiento">
            <Tabla filas={10} datos={Object.entries(t.por_procedimiento).map(([codigo, v]: [string, any]) => ({ codigo, ...v }))}
              alClic={(r) => nav(`/contratacion?estado=TODOS&procedimiento=${r.codigo}&anio=${t.anio}`)} columnas={[
                { Header: 'Procedimiento', accessor: 'nombre', minWidth: 160 },
                { Header: 'Procesos', accessor: 'cantidad', hAlign: 'End', width: 90 },
                { Header: 'Presupuesto', accessor: 'presupuesto', hAlign: 'End', minWidth: 170, Cell: ({ value }) => dolares(value) },
              ]} />
          </Seccion>
        </div>
      </>}
    </DynamicPage>
  );
}
