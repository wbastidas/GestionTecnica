import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ErrorApi } from './api';

/** Carga datos de la API con estado de carga y error. Vuelve a cargar cuando cambia la ruta. */
export function useDatos<T = any>(ruta: string | null, deps: unknown[] = []) {
  const [datos, setDatos] = useState<T | undefined>();
  const [error, setError] = useState<ErrorApi | null>(null);
  const [cargando, setCargando] = useState(false);
  const ctrl = useRef<AbortController | null>(null);

  const recargar = useCallback(async () => {
    if (!ruta) return;
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    setCargando(true);
    setError(null);
    try {
      setDatos(await api<T>(ruta, { senal: c.signal }));
    } catch (e) {
      if ((e as Error).name !== 'AbortError') setError(e as ErrorApi);
    } finally {
      if (ctrl.current === c) setCargando(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ruta, ...deps]);

  useEffect(() => {
    void recargar();
    return () => ctrl.current?.abort();
  }, [recargar]);

  return { datos, error, cargando, recargar, setDatos };
}

/** Posición GPS del dispositivo (con precisión). */
export function obtenerGps(): Promise<{ lat: number; lon: number; precision: number }> {
  return new Promise((ok, mal) => {
    if (!navigator.geolocation) return mal(new Error('El dispositivo no tiene GPS'));
    navigator.geolocation.getCurrentPosition(
      (p) => ok({ lat: p.coords.latitude, lon: p.coords.longitude, precision: p.coords.accuracy }),
      (e) => mal(new Error(e.code === 1 ? 'Permita el acceso a la ubicación' : 'No se pudo obtener la ubicación')),
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 30000 },
    );
  });
}

export function useEnLinea() {
  const [enLinea, setEnLinea] = useState(navigator.onLine);
  useEffect(() => {
    const a = () => setEnLinea(true);
    const b = () => setEnLinea(false);
    window.addEventListener('online', a);
    window.addEventListener('offline', b);
    return () => {
      window.removeEventListener('online', a);
      window.removeEventListener('offline', b);
    };
  }, []);
  return enLinea;
}
