// Lectura del código del poste (QR o código de barras) con la cámara trasera del teléfono.
// La librería se carga solo al abrir el escáner y funciona sin conexión (queda en la caché de la PWA).
import { Bar, Button, Dialog, MessageStrip } from '@ui5/webcomponents-react';
import { useEffect, useRef, useState } from 'react';

function DialogoEscaner({ alLeer, alCerrar }: { alLeer: (texto: string) => void; alCerrar: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let controles: { stop: () => void } | undefined;
    let cancelado = false;
    (async () => {
      try {
        const { BrowserMultiFormatReader } = await import('@zxing/browser');
        if (cancelado || !video.current) return;
        const lector = new BrowserMultiFormatReader();
        controles = await lector.decodeFromConstraints(
          { video: { facingMode: { ideal: 'environment' } } },
          video.current,
          (resultado) => {
            if (resultado && !cancelado) {
              cancelado = true;
              controles?.stop();
              alLeer(resultado.getText().trim());
            }
          },
        );
        if (cancelado) controles.stop();
      } catch (e: any) {
        setError(e?.name === 'NotAllowedError' ? 'Permita el uso de la cámara para escanear.' : 'No se pudo abrir la cámara.');
      }
    })();
    return () => {
      cancelado = true;
      controles?.stop();
    };
  }, [alLeer]);

  return (
    <Dialog open headerText="Escanear código del poste" onClose={alCerrar} style={{ width: 'min(30rem, 96vw)' }}
      footer={<Bar design="Footer" endContent={<Button design="Transparent" onClick={alCerrar}>Cancelar</Button>} />}>
      {error ? <MessageStrip design="Negative" hideCloseButton>{error}</MessageStrip> : (
        <video ref={video} muted playsInline style={{ width: '100%', borderRadius: 8, background: '#000' }} aria-label="Vista de la cámara" />
      )}
    </Dialog>
  );
}

/** Botón que abre la cámara y devuelve el texto leído. */
export default function BotonEscaner({ alLeer }: { alLeer: (texto: string) => void }) {
  const [abierto, setAbierto] = useState(false);
  return (
    <>
      <Button icon="bar-code" tooltip="Escanear código del poste" accessibleName="Escanear código del poste" onClick={() => setAbierto(true)} />
      {abierto && <DialogoEscaner alCerrar={() => setAbierto(false)} alLeer={(t) => { setAbierto(false); alLeer(t); }} />}
    </>
  );
}
