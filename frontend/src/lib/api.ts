// Cliente de la API: mismo origen, cookie HttpOnly de sesión y cabecera CSRF (doble envío).

export class ErrorApi extends Error {
  status: number;
  codigo: string;
  errores?: { campo: string; mensaje: string }[];
  constructor(status: number, codigo: string, mensaje: string, errores?: { campo: string; mensaje: string }[]) {
    super(mensaje);
    this.status = status;
    this.codigo = codigo;
    this.errores = errores;
  }
}

function csrf(): string {
  const c = document.cookie.split('; ').find((x) => x.startsWith('gt_csrf='));
  return c ? decodeURIComponent(c.split('=')[1]) : '';
}

/** Fallo pasajero: sin señal, servidor ocupado (503 «ocupado», base de datos en uso), límite de peticiones (429)
 * o proxy sin respuesta (502/504). Los formularios de campo lo tratan igual que «sin conexión»: guardan en la
 * bandeja de salida y reintentan solos. Es seguro porque el servidor es idempotente (client_uuid o huella). */
export function esTransitorio(e: unknown): boolean {
  if (!(e instanceof ErrorApi)) return false;
  return ['sin_conexion', 'ocupado', 'limite'].includes(e.codigo) || [429, 502, 503, 504].includes(e.status);
}

export interface Opciones {
  metodo?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  cuerpo?: unknown;
  formulario?: FormData;
  binario?: boolean;
  senal?: AbortSignal;
}

export async function api<T = any>(ruta: string, op: Opciones = {}): Promise<T> {
  const metodo = op.metodo ?? (op.cuerpo !== undefined || op.formulario ? 'POST' : 'GET');
  const cabeceras: Record<string, string> = { Accept: 'application/json' };
  if (metodo !== 'GET') cabeceras['X-CSRF-Token'] = csrf();
  let body: BodyInit | undefined;
  if (op.formulario) body = op.formulario;
  else if (op.cuerpo !== undefined) {
    cabeceras['Content-Type'] = 'application/json';
    body = JSON.stringify(op.cuerpo);
  }
  let r: Response;
  try {
    r = await fetch('/api' + ruta, { method: metodo, headers: cabeceras, body, credentials: 'same-origin', signal: op.senal });
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e;
    throw new ErrorApi(0, 'sin_conexion', 'Sin conexión con el servidor');
  }
  if (r.status === 401) {
    window.dispatchEvent(new CustomEvent('sesion-expirada'));
  }
  if (!r.ok) {
    let det: any = {};
    try {
      det = (await r.json()).detail ?? {};
    } catch {
      /* respuesta sin JSON */
    }
    if (typeof det === 'string') det = { mensaje: det };
    throw new ErrorApi(r.status, det.codigo ?? 'error', det.mensaje ?? `Error ${r.status}`, det.errores);
  }
  if (op.binario) return (await r.blob()) as T;
  const tipo = r.headers.get('content-type') ?? '';
  return (tipo.includes('json') ? await r.json() : await r.text()) as T;
}

export const get = <T = any>(ruta: string) => api<T>(ruta);
export const post = <T = any>(ruta: string, cuerpo: unknown = {}) => api<T>(ruta, { metodo: 'POST', cuerpo });
export const put = <T = any>(ruta: string, cuerpo: unknown) => api<T>(ruta, { metodo: 'PUT', cuerpo });
export const patch = <T = any>(ruta: string, cuerpo: unknown) => api<T>(ruta, { metodo: 'PATCH', cuerpo });

export function qs(p: Record<string, unknown>): string {
  const u = new URLSearchParams();
  Object.entries(p).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') u.set(k, String(v));
  });
  const s = u.toString();
  return s ? '?' + s : '';
}

export async function descargar(ruta: string, nombre: string, metodo: 'GET' | 'POST' = 'GET', cuerpo?: unknown) {
  const blob = await api<Blob>(ruta, { metodo, cuerpo, binario: true });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export interface Pagina<T> {
  total: number;
  pagina: number;
  tam: number;
  items: T[];
}
