// Formatos para Ecuador (es-EC, America/Guayaquil).
const ZONA = 'America/Guayaquil';

export function fechaHora(v?: string | null): string {
  if (!v) return '—';
  return new Date(v).toLocaleString('es-EC', { timeZone: ZONA, dateStyle: 'short', timeStyle: 'short' });
}

export function fecha(v?: string | null): string {
  if (!v) return '—';
  const d = v.length === 10 ? new Date(v + 'T12:00:00') : new Date(v);
  return d.toLocaleDateString('es-EC', { timeZone: ZONA });
}

export function hora(v?: string | null): string {
  if (!v) return '—';
  return new Date(v).toLocaleTimeString('es-EC', { timeZone: ZONA, hour: '2-digit', minute: '2-digit' });
}

export function numero(v?: number | null, dec = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return Number(v).toLocaleString('es-EC', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export function pct(v?: number | null, dec = 0): string {
  return v === null || v === undefined ? '—' : numero(v * 100, dec) + ' %';
}

export function etiqueta(v?: string | null): string {
  if (!v) return '—';
  // Los códigos no llevan tildes; toda palabra terminada en -ción o -sión (singular) sí: MEDICION → Medición
  const t = v.replace(/_/g, ' ').toLowerCase().replace(/([cs])ion\b/g, '$1ión');
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Fecha y hora local para <input type=datetime-local> y de vuelta a ISO con zona -05:00. */
export function aLocalInput(d: Date = new Date()): string {
  const l = new Date(d.toLocaleString('en-US', { timeZone: ZONA }));
  const p = (n: number) => String(n).padStart(2, '0');
  return `${l.getFullYear()}-${p(l.getMonth() + 1)}-${p(l.getDate())}T${p(l.getHours())}:${p(l.getMinutes())}`;
}

export function deLocalInput(v: string): string {
  return v.length === 16 ? `${v}:00-05:00` : v;
}

export function hoyLocal(): string {
  return aLocalInput().slice(0, 10);
}

export function uuid(): string {
  if (crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// Colores semánticos para estados (diseño de Tag de UI5)
type Diseno = 'Positive' | 'Negative' | 'Critical' | 'Information' | 'Neutral' | 'Set2';
const DISENOS: Record<string, Diseno> = {
  INSTALADO: 'Positive', DISPONIBLE: 'Information', RESERVADO: 'Set2', RECIBIDO: 'Neutral', RETIRADO: 'Critical',
  EN_TALLER: 'Critical', BAJA: 'Neutral', HURTADO: 'Negative', SINIESTRADO: 'Negative',
  ABIERTA: 'Negative', EN_GESTION: 'Critical', ESCALADA: 'Negative', CORREGIDA: 'Positive', CERRADA: 'Positive',
  JUSTIFICADA: 'Information', PENDIENTE_SIG: 'Critical', EN_ANALISIS: 'Critical', CORREGIDA_SISTEMA: 'Positive', CORREGIDA_SIG: 'Positive',
  BORRADOR: 'Neutral', ENVIADO: 'Information', REVISADO: 'Set2', APROBADO: 'Positive', DEVUELTO: 'Negative',
  GENERADA: 'Neutral', CONFIRMADA: 'Information', APROBADA_JEFE: 'Set2', APROBADA: 'Positive', EXPORTADA: 'Positive',
  RECHAZADA: 'Negative',
  NUEVO: 'Negative', VALIDADO: 'Critical', ASIGNADO: 'Information', EN_CAMINO: 'Information', EN_SITIO: 'Set2',
  RESUELTO: 'Positive', CERRADO: 'Positive', DUPLICADO: 'Neutral', IMPROCEDENTE: 'Neutral',
  SUBUTILIZADO: 'Information', NORMAL: 'Positive', ALTO: 'Critical', SOBRECARGADO: 'Negative',
  BAJO: 'Positive', MEDIO: 'Information', CRITICO: 'Negative',
  ALTA: 'Negative', MEDIA: 'Critical', BAJA_SEV: 'Information',
  PENDIENTE: 'Critical', ATENDIDA: 'Positive', OK: 'Positive', ERROR: 'Negative',
  PENDIENTE_JEFE: 'Critical', PENDIENTE_DIRECTOR: 'Critical',
};

export function diseno(v?: string | null): Diseno {
  return (v && DISENOS[v]) || 'Neutral';
}

export const PRIORIDADES: Record<number, { texto: string; diseno: Diseno }> = {
  1: { texto: 'Crítica', diseno: 'Negative' },
  2: { texto: 'Alta', diseno: 'Critical' },
  3: { texto: 'Media', diseno: 'Information' },
  4: { texto: 'Baja', diseno: 'Neutral' },
};

export const COLORES_BANDA: Record<string, string> = {
  SUBUTILIZADO: '#5d9bd5', NORMAL: '#36a41d', ALTO: '#e76500', SOBRECARGADO: '#d20a0a',
  BAJO: '#36a41d', MEDIO: '#5d9bd5', CRITICO: '#d20a0a',
};
