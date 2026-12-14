// Piezas reutilizables con patrones Fiori: mensajes, estados, tabla, diálogos de acción y gráficos simples.
import {
  AnalyticalTable,
  BusyIndicator,
  Button,
  Dialog,
  FlexBox,
  IllustratedMessage,
  Label,
  MessageStrip,
  Tag,
  TextArea,
  Title,
  Toast,
  Bar,
  DatePicker,
  DateTimePicker,
} from '@ui5/webcomponents-react';
import type React from 'react';
import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';
import { ErrorApi } from '../lib/api';
import { diseno, etiqueta, PRIORIDADES } from '../lib/formato';

export function Estado({ valor, texto }: { valor?: string | null; texto?: string }) {
  if (!valor) return <span>—</span>;
  return <Tag design={diseno(valor)} hideStateIcon>{texto ?? etiqueta(valor)}</Tag>;
}

export function Prioridad({ valor }: { valor: number }) {
  const p = PRIORIDADES[valor] ?? PRIORIDADES[4];
  return <Tag design={p.diseno}>{p.texto}</Tag>;
}

export function MensajeError({ error }: { error?: ErrorApi | Error | null }) {
  if (!error) return null;
  const e = error as ErrorApi;
  return (
    <MessageStrip design="Negative" hideCloseButton style={{ margin: '0.5rem 0' }}>
      {e.message}
      {e.errores?.length ? ': ' + e.errores.map((x) => `${x.campo} — ${x.mensaje}`).join('; ') : ''}
    </MessageStrip>
  );
}

export function Cargando({ activo, children }: { activo: boolean; children?: ReactNode }) {
  return (
    <BusyIndicator active={activo} delay={300} style={{ width: '100%', display: 'block' }}>
      {children}
    </BusyIndicator>
  );
}

export function Vacio({ titulo = 'Sin datos', texto = '' }: { titulo?: string; texto?: string }) {
  return <IllustratedMessage name="NoData" titleText={titulo} subtitleText={texto} />;
}

export interface Columna {
  Header: string;
  accessor: string;
  Cell?: (p: { value: any; row: { original: any } }) => ReactNode;
  width?: number;
  minWidth?: number;
  hAlign?: 'Begin' | 'End' | 'Center';
}

export function Tabla({ datos, columnas, alClic, filas = 15, cargando = false, sinDatos = 'Sin registros', altoFila }: {
  datos: any[] | undefined;
  columnas: Columna[];
  alClic?: (fila: any) => void;
  filas?: number;
  cargando?: boolean;
  sinDatos?: string;
  altoFila?: number;
}) {
  return (
    <AnalyticalTable
      rowHeight={altoFila}
      data={datos ?? []}
      columns={columnas as any}
      visibleRows={filas}
      loading={cargando}
      noDataText={sinDatos}
      sortable
      filterable={false}
      scaleWidthMode="Smart"
      onRowClick={alClic ? (e: any) => alClic(e.detail.row.original) : undefined}
      style={{ cursor: alClic ? 'pointer' : undefined }}
    />
  );
}

/** Barras horizontales (conteos por categoría) sin dependencias externas. */
export function Barras({ datos, colores = {}, alto = 22 }: {
  datos: { etiqueta: string; valor: number; clave?: string }[];
  colores?: Record<string, string>;
  alto?: number;
}) {
  const max = Math.max(1, ...datos.map((d) => d.valor));
  return (
    <div role="list" style={{ display: 'grid', gap: 6 }}>
      {datos.map((d) => (
        <div role="listitem" key={d.clave ?? d.etiqueta} style={{ display: 'grid', gridTemplateColumns: '9rem 1fr 3.5rem', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: '0.8rem' }}>{d.etiqueta}</span>
          <div style={{ background: 'var(--sapNeutralBackground)', height: alto, borderRadius: 4 }}>
            <div style={{ width: `${(d.valor / max) * 100}%`, height: '100%', borderRadius: 4,
                          background: colores[d.clave ?? d.etiqueta] ?? 'var(--sapChart_OrderedColor_1)' }} />
          </div>
          <b style={{ textAlign: 'right' }}>{d.valor.toLocaleString('es-EC')}</b>
        </div>
      ))}
    </div>
  );
}

/** Curva horaria (SVG) para cargabilidad: varias series de 24 valores. */
export function Curva({ series, alto = 160, max }: {
  series: { nombre: string; valores: number[]; color: string; punteada?: boolean }[];
  alto?: number;
  max?: number;
}) {
  const ancho = 480;
  const m = max ?? Math.max(1, ...series.flatMap((s) => s.valores));
  const px = (i: number, n: number) => 30 + (i / Math.max(1, n - 1)) * (ancho - 40);
  const py = (v: number) => alto - 20 - (v / m) * (alto - 30);
  return (
    <svg viewBox={`0 0 ${ancho} ${alto}`} style={{ width: '100%', maxWidth: 640 }} role="img" aria-label="Curva horaria">
      <line x1={30} y1={alto - 20} x2={ancho - 10} y2={alto - 20} stroke="var(--sapList_BorderColor)" />
      {[0, 6, 12, 18, 23].map((h) => (
        <text key={h} x={px(h, 24)} y={alto - 5} fontSize={10} textAnchor="middle" fill="var(--sapContent_LabelColor)">{h}h</text>
      ))}
      <text x={2} y={py(m) + 4} fontSize={10} fill="var(--sapContent_LabelColor)">{m.toFixed(m < 3 ? 2 : 0)}</text>
      {series.map((s) => (
        <polyline key={s.nombre} fill="none" stroke={s.color} strokeWidth={2} strokeDasharray={s.punteada ? '5 4' : undefined}
                  points={s.valores.map((v, i) => `${px(i, s.valores.length)},${py(v)}`).join(' ')} />
      ))}
      {series.map((s, i) => (
        <text key={s.nombre + 'l'} x={40 + i * 140} y={12} fontSize={11} fill={s.color}>■ {s.nombre}</text>
      ))}
    </svg>
  );
}

// ---------- Avisos (Toast) ----------
const AvisoCtx = createContext<(t: string) => void>(() => {});
export function ProveedorAvisos({ children }: { children: ReactNode }) {
  const [texto, setTexto] = useState('');
  const [abierto, setAbierto] = useState(false);
  const avisar = useCallback((t: string) => {
    setTexto(t);
    setAbierto(true);
  }, []);
  return (
    <AvisoCtx.Provider value={avisar}>
      {children}
      <Toast open={abierto} onClose={() => setAbierto(false)} duration={3500}>{texto}</Toast>
    </AvisoCtx.Provider>
  );
}
export const useAviso = () => useContext(AvisoCtx);

/** Diálogo de confirmación con comentario opcional u obligatorio. */
export function DialogoAccion({ abierto, titulo, texto, boton = 'Confirmar', diseno: dis = 'Emphasized', comentario,
  obligatorio = false, alCerrar, alConfirmar, children }: {
  abierto: boolean;
  titulo: string;
  texto?: string;
  boton?: string;
  diseno?: 'Emphasized' | 'Negative' | 'Positive' | 'Default';
  comentario?: string;
  obligatorio?: boolean;
  alCerrar: () => void;
  alConfirmar: (comentario: string) => Promise<void>;
  children?: ReactNode;
}) {
  const [valor, setValor] = useState('');
  const [error, setError] = useState<Error | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const confirmar = async () => {
    setOcupado(true);
    setError(null);
    try {
      await alConfirmar(valor);
      setValor('');
      alCerrar();
    } catch (e) {
      setError(e as Error);
    } finally {
      setOcupado(false);
    }
  };
  return (
    <Dialog open={abierto} headerText={titulo} onClose={alCerrar} style={{ width: 'min(32rem, 95vw)' }}
      footer={
        <Bar design="Footer" endContent={
          <>
            <Button design={dis} disabled={ocupado || (obligatorio && !valor.trim())} onClick={confirmar}>{boton}</Button>
            <Button design="Transparent" onClick={alCerrar}>Cancelar</Button>
          </>
        } />
      }>
      <FlexBox direction="Column" style={{ gap: '0.5rem' }}>
        {texto && <span>{texto}</span>}
        {children}
        {comentario !== undefined && (
          <>
            <Label required={obligatorio}>{comentario}</Label>
            <TextArea value={valor} rows={3} onInput={(e: any) => setValor(e.target.value)} />
          </>
        )}
        <MensajeError error={error} />
      </FlexBox>
    </Dialog>
  );
}

export function Seccion({ titulo, children, acciones }: { titulo: string; children: ReactNode; acciones?: ReactNode }) {
  return (
    <section style={{ background: 'var(--sapGroup_ContentBackground)', border: '1px solid var(--sapGroup_ContentBorderColor)',
                      borderRadius: 12, padding: '1rem', marginBottom: '1rem' }}>
      <FlexBox justifyContent="SpaceBetween" alignItems="Center" style={{ marginBottom: '0.5rem' }}>
        <Title level="H5">{titulo}</Title>
        <div>{acciones}</div>
      </FlexBox>
      {children}
    </section>
  );
}

export function Campo({ etiqueta: e, children }: { etiqueta: string; children: ReactNode }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
      <Label>{e}</Label>
      <span style={{ fontSize: '0.875rem', overflowWrap: 'anywhere' }}>{children ?? '—'}</span>
    </div>
  );
}

export function Rejilla({ children, min = 180 }: { children: ReactNode; min?: number }) {
  return <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(${min}px, 1fr))`, gap: '0.75rem 1.5rem', width: '100%', flex: '1 1 auto' }}>{children}</div>;
}

/** Fecha y hora local. Valor interno "AAAA-MM-DDTHH:MM" (el formato que espera la API); se muestra dd/MM/aaaa HH:mm
 *  y en teléfonos abre el selector táctil en lugar de pedir que se escriba el formato. */
export function FechaHora({ valor, alCambiar, max, deshabilitado, style }: {
  valor?: string; alCambiar: (v: string) => void; max?: string; deshabilitado?: boolean; style?: React.CSSProperties;
}) {
  return (
    <DateTimePicker value={valor ?? ''} valueFormat="yyyy-MM-dd'T'HH:mm" displayFormat="dd/MM/yyyy HH:mm" placeholder="dd/mm/aaaa hh:mm"
      maxDate={max} disabled={deshabilitado} style={{ width: '100%', ...style }}
      onChange={(e: any) => alCambiar(e.target.value ?? '')} />
  );
}

/** Fecha local "AAAA-MM-DD" mostrada como dd/MM/aaaa. */
export function Fecha({ valor, alCambiar, max, deshabilitado }: {
  valor?: string; alCambiar: (v: string) => void; max?: string; deshabilitado?: boolean;
}) {
  return (
    <DatePicker value={valor ?? ''} valueFormat="yyyy-MM-dd" displayFormat="dd/MM/yyyy" placeholder="dd/mm/aaaa" maxDate={max}
      disabled={deshabilitado} style={{ width: '100%' }} onChange={(e: any) => alCambiar(e.target.value ?? '')} />
  );
}
