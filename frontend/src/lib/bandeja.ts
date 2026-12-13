// Bandeja de salida sin conexión: los formularios de campo se guardan en IndexedDB con un client_uuid
// y se envían cuando vuelve la señal. El servidor es idempotente por client_uuid, así que reintentar es seguro.
import { openDB, type IDBPDatabase } from 'idb';
import { api, esTransitorio, type ErrorApi } from './api';

export interface Pendiente {
  id: string; // client_uuid
  tipo: 'REPORTE' | 'INCIDENTE' | 'EVENTO_TRAFO';
  descripcion: string;
  ruta: string; // ruta de la API
  cuerpo: any;
  fotos: { clave: string; campo: string; tipo?: string; bucket?: string; lat?: number; lon?: number; precision?: number }[];
  creado: string;
  intentos: number;
  error?: string;
  usuario?: string; // quien lo creó: solo se envía con su propia sesión
}

// Usuario de la sesión actual. Un pendiente nunca se envía con la sesión de otra persona que use el mismo teléfono.
let usuarioActual: string | null = null;
export function fijarUsuario(username: string | null) {
  usuarioActual = username;
  if (username) void sincronizar();
}

let _db: Promise<IDBPDatabase> | null = null;
function bd() {
  _db ??= openDB('gestion-tecnica', 1, {
    upgrade(db) {
      db.createObjectStore('pendientes', { keyPath: 'id' });
      db.createObjectStore('fotos');
      db.createObjectStore('borradores');
    },
  });
  return _db;
}

export async function guardarFoto(clave: string, archivo: Blob) {
  await (await bd()).put('fotos', archivo, clave);
}

export async function encolar(p: Omit<Pendiente, 'creado' | 'intentos' | 'usuario'>) {
  await (await bd()).put('pendientes', { ...p, usuario: usuarioActual ?? undefined, creado: new Date().toISOString(), intentos: 0 });
  avisar();
}

export async function pendientes(): Promise<Pendiente[]> {
  return (await bd()).getAll('pendientes');
}

export async function descartar(id: string) {
  const db = await bd();
  const p: Pendiente | undefined = await db.get('pendientes', id);
  for (const f of p?.fotos ?? []) await db.delete('fotos', f.clave);
  await db.delete('pendientes', id);
  avisar();
}

// Borradores locales (p. ej. el reporte diario mientras se llena)
export async function guardarBorrador(clave: string, datos: unknown) {
  await (await bd()).put('borradores', datos, clave);
}
export async function leerBorrador<T>(clave: string): Promise<T | undefined> {
  return (await bd()).get('borradores', clave);
}
export async function borrarBorrador(clave: string) {
  await (await bd()).delete('borradores', clave);
}

function avisar() {
  window.dispatchEvent(new CustomEvent('bandeja-cambio'));
}

/** Sube las fotos pendientes (con su GPS) y reemplaza los marcadores por los id de archivo. */
async function subirFotos(p: Pendiente, db: IDBPDatabase): Promise<Record<string, number>> {
  const ids: Record<string, number> = {};
  for (const f of p.fotos) {
    const blob: Blob | undefined = await db.get('fotos', f.clave);
    if (!blob) continue;
    const fd = new FormData();
    fd.append('archivo', blob, f.clave + (blob.type === 'image/png' ? '.png' : '.jpg'));
    fd.append('bucket', f.bucket ?? (p.tipo === 'INCIDENTE' ? 'incidentes-media' : 'fotos-activos'));
    if (f.lat !== undefined) fd.append('lat', String(f.lat));
    if (f.lon !== undefined) fd.append('lon', String(f.lon));
    if (f.precision !== undefined) fd.append('precision_m', String(f.precision));
    const r = await api<{ id: number }>('/archivos', { formulario: fd });
    ids[f.clave] = r.id;
  }
  return ids;
}

function reemplazar(obj: any, ids: Record<string, number>): any {
  if (Array.isArray(obj)) return obj.map((x) => reemplazar(x, ids));
  if (obj && typeof obj === 'object') {
    const r: any = {};
    for (const [k, v] of Object.entries(obj)) r[k] = reemplazar(v, ids);
    if (typeof r.archivo_clave === 'string' && ids[r.archivo_clave]) {
      r.archivo_id = ids[r.archivo_clave];
      delete r.archivo_clave;
    }
    return r;
  }
  if (typeof obj === 'string' && obj.startsWith('foto:') && ids[obj.slice(5)]) return ids[obj.slice(5)];
  return obj;
}

let enCurso = false;
/** Envía todo lo pendiente. Devuelve cuántos se enviaron. */
export async function sincronizar(): Promise<number> {
  if (enCurso || !navigator.onLine || !usuarioActual) return 0;
  enCurso = true;
  let n = 0;
  try {
    const db = await bd();
    for (const p of (await db.getAll('pendientes')) as Pendiente[]) {
      if (p.usuario && p.usuario !== usuarioActual) continue;
      try {
        const ids = await subirFotos(p, db);
        const { __enviar, ...cuerpo } = p.cuerpo ?? {};
        const r = await api(p.ruta, { metodo: 'POST', cuerpo: reemplazar(cuerpo, ids) });
        if (p.tipo === 'REPORTE' && r?.id && __enviar) await api(`/reportes/${r.id}/enviar`, { metodo: 'POST' });
        await descartar(p.id);
        n++;
      } catch (e) {
        const err = e as ErrorApi;
        if (esTransitorio(err)) break; // sin señal o servidor ocupado: se reintenta en el próximo ciclo
        await db.put('pendientes', { ...p, intentos: p.intentos + 1, error: err.message });
        avisar();
      }
    }
  } finally {
    enCurso = false;
  }
  return n;
}

window.addEventListener('online', () => void sincronizar());
setInterval(() => void sincronizar(), 60_000);
