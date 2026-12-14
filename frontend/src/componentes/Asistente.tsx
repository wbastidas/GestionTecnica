// Asistente por pasos (patrón Wizard de Fiori) dentro de un diálogo: valida cada paso antes de avanzar.
import { Bar, Button, Dialog, MessageStrip, Wizard, WizardStep } from '@ui5/webcomponents-react';
import { useState, type ReactNode } from 'react';
import { MensajeError } from './Comunes';

export interface Paso {
  titulo: string;
  icono: string;
  contenido: ReactNode;
  /** Devuelve el motivo por el que no se puede avanzar, o null si el paso está completo. */
  validar?: () => string | null;
}

export default function Asistente({ titulo, pasos, alCerrar, alTerminar, textoFinal = 'Registrar', disenoFinal = 'Emphasized', ocupado = false, error, ancho = '44rem' }: {
  titulo: string;
  pasos: Paso[];
  alCerrar: () => void;
  alTerminar: () => void;
  textoFinal?: string;
  disenoFinal?: 'Emphasized' | 'Negative';
  ocupado?: boolean;
  error?: Error | null;
  ancho?: string;
}) {
  const [paso, setPaso] = useState(0);
  const [alcanzado, setAlcanzado] = useState(0);
  const [falta, setFalta] = useState<string | null>(null);

  const avanzar = () => {
    const motivo = pasos[paso].validar?.() ?? null;
    setFalta(motivo);
    if (motivo) return false;
    if (paso < pasos.length - 1) {
      setPaso(paso + 1);
      setAlcanzado(Math.max(alcanzado, paso + 1));
    }
    return true;
  };
  const terminar = () => {
    // Revalida todos los pasos: el usuario pudo volver atrás y cambiar datos
    for (let i = 0; i < pasos.length; i++) {
      const motivo = pasos[i].validar?.() ?? null;
      if (motivo) {
        setPaso(i);
        setFalta(motivo);
        return;
      }
    }
    setFalta(null);
    alTerminar();
  };
  const ultimo = paso === pasos.length - 1;

  return (
    <Dialog open headerText={titulo} onClose={alCerrar} style={{ width: `min(${ancho}, 98vw)` }} stretch={window.innerWidth < 600}
      footer={<Bar design="Footer" endContent={<>
        {paso > 0 && <Button onClick={() => { setFalta(null); setPaso(paso - 1); }}>Anterior</Button>}
        {ultimo
          ? <Button design={disenoFinal} disabled={ocupado} onClick={terminar}>{ocupado ? 'Registrando…' : textoFinal}</Button>
          : <Button design="Emphasized" onClick={avanzar}>Siguiente</Button>}
        <Button design="Transparent" onClick={alCerrar}>Cancelar</Button>
      </>} />}>
      <Wizard style={{ height: 'min(60vh, 560px)' }} onStepChange={(e: any) => {
        const i = Number(e.detail.step.dataset.paso);
        if (i <= alcanzado) setPaso(i);
      }}>
        {pasos.map((p, i) => (
          <WizardStep key={p.titulo} titleText={p.titulo} icon={p.icono} selected={i === paso} disabled={i > alcanzado} data-paso={String(i)}>
            {i === paso && p.contenido}
          </WizardStep>
        ))}
      </Wizard>
      {falta && <MessageStrip design="Critical" hideCloseButton style={{ marginTop: 6 }}>{falta}</MessageStrip>}
      <MensajeError error={error ?? null} />
    </Dialog>
  );
}
