// Captura de fotos desde la cámara del dispositivo, con GPS. Si no hay señal, la foto queda en el dispositivo
// (IndexedDB) y se sube desde la bandeja de salida; el formulario guarda una referencia "archivo_clave".
import { Button, Option, Select } from '@ui5/webcomponents-react';
import { useRef, useState } from 'react';
import { api, esTransitorio } from '../lib/api';
import { guardarFoto } from '../lib/bandeja';
import { uuid } from '../lib/formato';
import { obtenerGps } from '../lib/hooks';

export interface FotoTomada {
  tipo: string;
  archivo_id?: number;
  archivo_clave?: string;
  vista: string;
  lat?: number;
  lon?: number;
  precision?: number;
}

export const TIPOS_FOTO: Record<string, string> = {
  PLACA: 'Placa del transformador',
  ESTRUCTURA_ANTES: 'Estructura antes',
  ESTRUCTURA_DESPUES: 'Estructura después',
  PUESTA_TIERRA: 'Puesta a tierra',
  OTRA: 'Otra',
};

async function reducir(archivo: File): Promise<Blob> {
  // Reduce a 1600 px para ahorrar datos móviles; el servidor vuelve a codificar y conserva el GPS reportado.
  try {
    const img = await createImageBitmap(archivo);
    const escala = Math.min(1, 1600 / Math.max(img.width, img.height));
    if (escala === 1) return archivo;
    const c = document.createElement('canvas');
    c.width = Math.round(img.width * escala);
    c.height = Math.round(img.height * escala);
    c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height);
    return await new Promise((ok) => c.toBlob((b) => ok(b ?? archivo), 'image/jpeg', 0.85));
  } catch {
    return archivo;
  }
}

export default function Fotos({ valor, alCambiar, tipos = Object.keys(TIPOS_FOTO), bucket = 'fotos-activos', permitirSinConexion = false }: {
  valor: FotoTomada[];
  alCambiar: (f: FotoTomada[]) => void;
  tipos?: string[];
  bucket?: string;
  permitirSinConexion?: boolean;
}) {
  const entrada = useRef<HTMLInputElement>(null);
  const [tipo, setTipo] = useState(tipos[0]);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState('');

  const tomar = async (archivo?: File) => {
    if (!archivo) return;
    setOcupado(true);
    setError('');
    try {
      const gps = await obtenerGps().catch(() => undefined);
      const blob = await reducir(archivo);
      const foto: FotoTomada = { tipo, vista: URL.createObjectURL(blob), ...gps };
      try {
        const fd = new FormData();
        fd.append('archivo', blob, 'foto.jpg');
        fd.append('bucket', bucket);
        if (gps) {
          fd.append('lat', String(gps.lat));
          fd.append('lon', String(gps.lon));
          fd.append('precision_m', String(gps.precision));
        }
        fd.append('fecha_captura', new Date().toISOString());
        foto.archivo_id = (await api<{ id: number }>('/archivos', { formulario: fd })).id;
      } catch (e: any) {
        if (!permitirSinConexion || !esTransitorio(e)) throw e;
        foto.archivo_clave = uuid();
        await guardarFoto(foto.archivo_clave, blob);
      }
      alCambiar([...valor, foto]);
    } catch (e: any) {
      setError(e.message ?? 'No se pudo guardar la foto');
    } finally {
      setOcupado(false);
      if (entrada.current) entrada.current.value = '';
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {tipos.length > 1 && (
          <Select onChange={(e: any) => setTipo(e.detail.selectedOption.value)} style={{ minWidth: '12rem' }} accessibleName="Tipo de foto">
            {tipos.map((t) => <Option key={t} value={t} selected={t === tipo}>{TIPOS_FOTO[t] ?? t}</Option>)}
          </Select>
        )}
        <Button icon="camera" disabled={ocupado} onClick={() => entrada.current?.click()}>{ocupado ? 'Guardando…' : 'Tomar foto'}</Button>
        <input ref={entrada} type="file" accept="image/*" capture="environment" hidden onChange={(e) => void tomar(e.target.files?.[0])} />
      </div>
      {error && <span style={{ color: 'var(--sapNegativeTextColor)' }}>{error}</span>}
      <div className="fotos">
        {valor.map((f, i) => (
          <figure key={i} style={{ margin: 0, textAlign: 'center' }}>
            <img src={f.vista} alt={TIPOS_FOTO[f.tipo] ?? f.tipo} />
            <figcaption style={{ fontSize: '0.7rem' }}>
              {TIPOS_FOTO[f.tipo] ?? f.tipo}{f.archivo_clave ? ' (pendiente)' : ''}{f.lat ? ' · GPS' : ''}
              <Button design="Transparent" icon="delete" tooltip="Quitar" onClick={() => alCambiar(valor.filter((_, j) => j !== i))} />
            </figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}

export const aRefs = (f: FotoTomada[]) => f.map((x) => (x.archivo_id ? { archivo_id: x.archivo_id, tipo: x.tipo } : { archivo_clave: x.archivo_clave, tipo: x.tipo }));
