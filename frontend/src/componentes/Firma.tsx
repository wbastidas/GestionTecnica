// Firma manuscrita en pantalla (dedo o lápiz). Entrega una imagen que se guarda como archivo con huella SHA-256.
import { Button } from '@ui5/webcomponents-react';
import { useEffect, useRef, useState } from 'react';

export default function Firma({ alCambiar, deshabilitado = false }: { alCambiar: (png: Blob | null) => void; deshabilitado?: boolean }) {
  const lienzo = useRef<HTMLCanvasElement>(null);
  const dibujando = useRef(false);
  const [vacia, setVacia] = useState(true);
  const hayTrazo = useRef(false);

  // El lienzo se dimensiona cuando tiene tamaño en pantalla (el formulario puede montarse oculto o cargando) y
  // cada vez que cambia de ancho (rotar el teléfono). Redimensionar borra el trazo, así que la firma se pide de nuevo.
  useEffect(() => {
    const c = lienzo.current!;
    const preparar = () => {
      const escala = window.devicePixelRatio || 1;
      const ancho = Math.round(c.clientWidth * escala), alto = Math.round(c.clientHeight * escala);
      if (!ancho || !alto || (c.width === ancho && c.height === alto)) return;
      c.width = ancho;
      c.height = alto;
      const ctx = c.getContext('2d')!;
      ctx.setTransform(escala, 0, 0, escala, 0, 0);
      ctx.lineWidth = 2.2;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.strokeStyle = '#0a2a5c';
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, c.clientWidth, c.clientHeight); // fondo blanco: el servidor recodifica a JPEG
      if (hayTrazo.current) {
        hayTrazo.current = false;
        setVacia(true);
        alCambiar(null);
      }
    };
    preparar();
    const obs = new ResizeObserver(preparar);
    obs.observe(c);
    return () => obs.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const punto = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top] as const;
  };
  const exportar = () => lienzo.current!.toBlob((b) => alCambiar(b), 'image/png');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxWidth: 480 }}>
      <canvas
        ref={lienzo}
        aria-label="Área de firma"
        style={{ width: '100%', height: 150, border: '1px dashed var(--sapField_BorderColor)', borderRadius: 8,
          background: '#fff', touchAction: 'none', opacity: deshabilitado ? 0.5 : 1 }}
        onPointerDown={(e) => {
          if (deshabilitado) return;
          dibujando.current = true;
          e.currentTarget.setPointerCapture(e.pointerId);
          const ctx = e.currentTarget.getContext('2d')!;
          const [x, y] = punto(e);
          ctx.beginPath();
          ctx.moveTo(x, y);
        }}
        onPointerMove={(e) => {
          if (!dibujando.current) return;
          const ctx = e.currentTarget.getContext('2d')!;
          const [x, y] = punto(e);
          ctx.lineTo(x, y);
          ctx.stroke();
        }}
        onPointerUp={() => {
          if (!dibujando.current) return;
          dibujando.current = false;
          hayTrazo.current = true;
          setVacia(false);
          exportar();
        }}
      />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <small>{vacia ? 'Firme dentro del recuadro' : 'Firma capturada'}</small>
        <Button design="Transparent" icon="eraser" disabled={vacia || deshabilitado} onClick={() => {
          const c = lienzo.current!;
          c.getContext('2d')!.fillRect(0, 0, c.clientWidth, c.clientHeight);
          hayTrazo.current = false;
          setVacia(true);
          alCambiar(null);
        }}>Borrar</Button>
      </div>
    </div>
  );
}
