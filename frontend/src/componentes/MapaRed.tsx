// Mapa de transformadores coloreado por banda de carga o de riesgo; consulta la vista visible.
import { SegmentedButton, SegmentedButtonItem } from '@ui5/webcomponents-react';
import { useCallback, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { get, qs } from '../lib/api';
import { COLORES_BANDA, etiqueta, pct } from '../lib/formato';
import Mapa, { type PuntoMapa } from './Mapa';

export default function MapaRed({ color = 'banda', alto = 420 }: { color?: 'banda' | 'riesgo'; alto?: number }) {
  const nav = useNavigate();
  const [modo, setModo] = useState(color);
  const [datos, setDatos] = useState<any[]>([]);
  const t = useRef<number | undefined>(undefined);
  const mover = useCallback((caja: any) => {
    window.clearTimeout(t.current);
    t.current = window.setTimeout(async () => {
      try { setDatos(await get('/red/mapa' + qs(caja))); } catch { /* sin conexión */ }
    }, 300);
  }, []);
  const puntos: PuntoMapa[] = datos.map((d) => ({
    id: d.id, lat: d.lat, lon: d.lon, radio: Math.max(4, Math.min(10, Math.sqrt(d.kva))),
    color: COLORES_BANDA[modo === 'banda' ? d.banda : d.riesgo] ?? '#8396a8',
    titulo: `${d.serie} · ${d.kva} kVA`,
    detalle: `Carga: ${etiqueta(d.banda)} (FU ${pct(d.fu_max)}) · Riesgo: ${etiqueta(d.riesgo)}`,
  }));
  return (
    <div>
      <SegmentedButton onSelectionChange={(e: any) => setModo(e.detail.selectedItems[0].dataset.modo)} style={{ marginBottom: 8 }}>
        <SegmentedButtonItem data-modo="banda" selected={modo === 'banda'}>Color por cargabilidad</SegmentedButtonItem>
        <SegmentedButtonItem data-modo="riesgo" selected={modo === 'riesgo'}>Color por riesgo</SegmentedButtonItem>
      </SegmentedButton>
      <Mapa alto={alto} puntos={puntos} ajustar={false} alMover={mover} alClicPunto={(id) => nav(`/transformadores/${id}`)} />
    </div>
  );
}
