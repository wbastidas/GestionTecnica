// Guía de procedimientos vigentes: etapas y documentos habilitantes que el sistema controla en cada uno.
import { DynamicPage, DynamicPageTitle, MessageStrip, Panel, Title } from '@ui5/webcomponents-react';
import { Cargando, MensajeError } from '../../componentes/Comunes';
import { useDatos } from '../../lib/hooks';

const CONDICION: Record<string, string> = {
  bs: 'solo bienes y servicios', obra: 'solo obras', consultoria: 'solo consultoría',
  comision: 'desde USD 100 000', sin_comision: 'menos de USD 100 000',
};

export default function Catalogo() {
  const { datos, error } = useDatos<any>('/contratacion/catalogo');
  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Procedimientos y requisitos</Title>}
      subheading={<span>Fases preparatoria y precontractual según la LOSNCP reformada (RO 140, 2025) y su Reglamento (D.E. 193). Guía de control documental: no reemplaza el criterio del área jurídica.</span>} />}>
      <MensajeError error={error} />
      {!datos && !error && <Cargando activo />}
      {datos && <>
        <MessageStrip design="Information" hideCloseButton style={{ marginBottom: 8 }}>
          Ínfima cuantía hasta USD {datos.umbrales.infima.toLocaleString('es-EC')} en el año por objeto; comisión técnica desde USD {datos.umbrales.comision.toLocaleString('es-EC')};
          desde USD {datos.umbrales.directores.toLocaleString('es-EC')} se suman los directores financiero y jurídico con voz. Menor cuantía, cotización, lista corta y contratación directa ya no existen.
        </MessageStrip>
        {datos.procedimientos.map((p: any) => (
          <Panel key={p.codigo} collapsed headerText={`${p.nombre} — ${p.base_legal}`} style={{ marginBottom: 6 }}>
            <p style={{ marginTop: 0 }}>Objetos: {p.objetos.map((o: string) => datos.tipos_objeto[o]).join(', ')}
              {p.monto_max ? ` · hasta USD ${Number(p.monto_max).toLocaleString('es-EC')}` : ''}{p.nota ? ` · ${p.nota}` : ''}</p>
            <ol>
              {p.etapas.map((e: any) => (
                <li key={e.codigo} style={{ marginBottom: 6 }}>
                  <b>{e.nombre}</b> <small>({e.fase === 'PREPARATORIA' ? 'preparatoria' : 'precontractual'} · {e.base_legal})</small>
                  <ul>
                    {e.documentos.map((d: any) => (
                      <li key={d.codigo}>{d.nombre}{d.obligatorio ? '' : ' (opcional)'}{d.condicion ? ` — ${CONDICION[d.condicion] ?? d.condicion}` : ''}
                        <small style={{ color: 'var(--sapContent_LabelColor)' }}> · {d.base_legal}</small></li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          </Panel>
        ))}
      </>}
    </DynamicPage>
  );
}
