// Mapa con MapLibre GL: puntos coloreados, mapa de calor, recorridos y selección de ubicación.
import maplibregl, { type GeoJSONSource, type Map as MapaML } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { useEffect, useRef } from 'react';

export interface PuntoMapa {
  id: string | number;
  lat: number;
  lon: number;
  color?: string;
  radio?: number;
  titulo?: string;
  detalle?: string;
}

interface Props {
  puntos?: PuntoMapa[];
  calor?: [number, number][];
  linea?: [number, number][]; // [lat, lon]
  marcador?: { lat: number; lon: number } | null;
  alto?: number | string;
  ajustar?: boolean;
  alClicPunto?: (id: string | number) => void;
  alClicMapa?: (lat: number, lon: number) => void;
  alMover?: (caja: { lat_min: number; lat_max: number; lon_min: number; lon_max: number }) => void;
}

const CENTRO: [number, number] = [-79.587, -2.134]; // Milagro
let teselas: string | null | undefined;

async function urlTeselas(): Promise<string | null> {
  if (teselas !== undefined) return teselas;
  try {
    const r = await fetch('/api/config');
    teselas = (await r.json()).mapa_teselas ?? null;
  } catch {
    teselas = null;
  }
  return teselas;
}

function estilo(url: string | null): maplibregl.StyleSpecification {
  return {
    version: 8,
    sources: url ? { base: { type: 'raster', tiles: [url], tileSize: 256, attribution: '© colaboradores de OpenStreetMap' } } : {},
    layers: [
      { id: 'fondo', type: 'background', paint: { 'background-color': '#eef1f4' } },
      ...(url ? [{ id: 'base', type: 'raster' as const, source: 'base' }] : []),
    ],
  };
}

const vacio = { type: 'FeatureCollection' as const, features: [] as any[] };

export default function Mapa({ puntos = [], calor, linea, marcador, alto = 420, ajustar = true, alClicPunto, alClicMapa, alMover }: Props) {
  const div = useRef<HTMLDivElement>(null);
  const mapa = useRef<MapaML | null>(null);
  const listo = useRef(false);
  const cb = useRef({ alClicPunto, alClicMapa, alMover });
  cb.current = { alClicPunto, alClicMapa, alMover };
  const marca = useRef<maplibregl.Marker | null>(null);

  useEffect(() => {
    let cancelado = false;
    void urlTeselas().then((url) => {
      if (cancelado || !div.current) return;
      const m = new maplibregl.Map({ container: div.current, style: estilo(url), center: CENTRO, zoom: 11, attributionControl: { compact: true } });
      m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
      m.on('load', () => {
        m.addSource('puntos', { type: 'geojson', data: vacio });
        m.addSource('calor', { type: 'geojson', data: vacio });
        m.addSource('linea', { type: 'geojson', data: vacio });
        m.addLayer({ id: 'calor', type: 'heatmap', source: 'calor', paint: { 'heatmap-radius': 25, 'heatmap-opacity': 0.75 } });
        m.addLayer({ id: 'linea', type: 'line', source: 'linea', paint: { 'line-color': '#0070f2', 'line-width': 3 } });
        m.addLayer({
          id: 'puntos', type: 'circle', source: 'puntos',
          paint: {
            'circle-color': ['coalesce', ['get', 'color'], '#0070f2'],
            'circle-radius': ['coalesce', ['get', 'radio'], 6],
            'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5,
          },
        });
        m.on('click', 'puntos', (e) => {
          const f = e.features?.[0];
          if (!f) return;
          const p = f.properties as any;
          if (p.titulo) new maplibregl.Popup({ closeButton: true }).setLngLat(e.lngLat)
            .setHTML(`<b>${escapar(p.titulo)}</b>${p.detalle ? '<br>' + escapar(p.detalle) : ''}`).addTo(m);
          cb.current.alClicPunto?.(p.id);
        });
        m.on('mouseenter', 'puntos', () => (m.getCanvas().style.cursor = 'pointer'));
        m.on('mouseleave', 'puntos', () => (m.getCanvas().style.cursor = ''));
        m.on('click', (e) => {
          if (m.queryRenderedFeatures(e.point, { layers: ['puntos'] }).length) return;
          cb.current.alClicMapa?.(e.lngLat.lat, e.lngLat.lng);
        });
        m.on('moveend', () => {
          const b = m.getBounds();
          cb.current.alMover?.({ lat_min: b.getSouth(), lat_max: b.getNorth(), lon_min: b.getWest(), lon_max: b.getEast() });
        });
        listo.current = true;
        m.fire('datos');
      });
      mapa.current = m;
    });
    return () => {
      cancelado = true;
      mapa.current?.remove();
      mapa.current = null;
      listo.current = false;
    };
  }, []);

  useEffect(() => {
    const aplicar = () => {
      const m = mapa.current;
      if (!m || !listo.current) return;
      (m.getSource('puntos') as GeoJSONSource).setData({
        type: 'FeatureCollection',
        features: puntos.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
          properties: { id: p.id, color: p.color, radio: p.radio, titulo: p.titulo, detalle: p.detalle } })),
      });
      (m.getSource('calor') as GeoJSONSource).setData({
        type: 'FeatureCollection',
        features: (calor ?? []).map(([lat, lon]) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: {} })),
      });
      (m.getSource('linea') as GeoJSONSource).setData(linea?.length
        ? { type: 'Feature', geometry: { type: 'LineString', coordinates: linea.map(([la, lo]) => [lo, la]) }, properties: {} }
        : vacio);
      const todos = [...puntos.map((p) => [p.lon, p.lat]), ...(linea ?? []).map(([la, lo]) => [lo, la]),
                     ...(marcador ? [[marcador.lon, marcador.lat]] : [])] as [number, number][];
      if (ajustar && todos.length) {
        const b = todos.reduce((acc, c) => acc.extend(c), new maplibregl.LngLatBounds(todos[0], todos[0]));
        m.fitBounds(b, { padding: 40, maxZoom: 16, duration: 0 });
      }
    };
    aplicar();
    mapa.current?.on('datos', aplicar);
    return () => {
      mapa.current?.off('datos', aplicar);
    };
  }, [puntos, calor, linea, marcador, ajustar]);

  useEffect(() => {
    const m = mapa.current;
    marca.current?.remove();
    marca.current = null;
    if (m && marcador) marca.current = new maplibregl.Marker({ color: '#d20a0a' }).setLngLat([marcador.lon, marcador.lat]).addTo(m);
  }, [marcador]);

  return <div ref={div} style={{ width: '100%', height: alto, borderRadius: 12, overflow: 'hidden' }} aria-label="Mapa" />;
}

function escapar(s: string) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
}
