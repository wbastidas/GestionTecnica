import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { ErrorApi, get, post } from './api';
import { fijarUsuario } from './bandeja';

export interface Usuario {
  id: number;
  username: string;
  nombre: string;
  persona_id: number | null;
  roles: string[];
  permisos: string[];
  ambito: { todo: boolean; zonas: { id: number; codigo: string; nombre: string }[] };
  vista_inicial: string;
  notificaciones_no_leidas: number;
  unidad: string;
  modo_autenticacion: 'oidc' | 'dev';
}

interface Sesion {
  usuario: Usuario | null;
  cargando: boolean;
  tiene: (...p: string[]) => boolean;
  recargar: () => Promise<void>;
  salir: () => Promise<void>;
}

const Ctx = createContext<Sesion>(null as unknown as Sesion);

export function ProveedorSesion({ children }: { children: ReactNode }) {
  const [usuario, setUsuario] = useState<Usuario | null>(null);
  const [cargando, setCargando] = useState(true);

  const recargar = useCallback(async () => {
    try {
      setUsuario(await get<Usuario>('/auth/yo'));
    } catch (e) {
      if ((e as ErrorApi).status === 401) setUsuario(null);
      // sin conexión: se conserva el usuario actual (respuesta en caché del service worker)
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    void recargar();
    const f = () => setUsuario(null);
    window.addEventListener('sesion-expirada', f);
    return () => window.removeEventListener('sesion-expirada', f);
  }, [recargar]);

  useEffect(() => fijarUsuario(usuario?.username ?? null), [usuario]);

  const tiene = useCallback((...p: string[]) => !!usuario && p.some((x) => usuario.permisos.includes(x)), [usuario]);

  const salir = useCallback(async () => {
    const r = await post<{ redirigir: string | null }>('/auth/logout');
    setUsuario(null);
    // Las respuestas de la API guardadas para trabajar sin señal no quedan para el siguiente usuario del equipo
    if ('caches' in window) await caches.delete('api-referencia').catch(() => false);
    if (r.redirigir) window.location.href = r.redirigir;
  }, []);

  return <Ctx.Provider value={{ usuario, cargando, tiene, recargar, salir }}>{children}</Ctx.Provider>;
}

export const useSesion = () => useContext(Ctx);
