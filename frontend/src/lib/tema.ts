// Tema visual: claro, oscuro, alto contraste o automático (según la preferencia del sistema operativo).
import { setTheme } from '@ui5/webcomponents-base/dist/config/Theme.js';

export const TEMAS = {
  auto: 'Automático (según el dispositivo)',
  sap_horizon: 'Claro',
  sap_horizon_dark: 'Oscuro',
  sap_horizon_hcw: 'Alto contraste claro',
  sap_horizon_hcb: 'Alto contraste oscuro',
} as const;
export type Tema = keyof typeof TEMAS;

const CLAVE = 'gt-tema';
const oscuro = window.matchMedia('(prefers-color-scheme: dark)');

export function temaGuardado(): Tema {
  const t = localStorage.getItem(CLAVE) as Tema | null;
  return t && t in TEMAS ? t : 'auto';
}

function resolver(t: Tema) {
  return t === 'auto' ? (oscuro.matches ? 'sap_horizon_dark' : 'sap_horizon') : t;
}

export function aplicarTema(t: Tema = temaGuardado()) {
  localStorage.setItem(CLAVE, t);
  const real = resolver(t);
  document.documentElement.dataset.tema = real.includes('dark') || real.endsWith('hcb') ? 'oscuro' : 'claro';
  void setTheme(real);
}

oscuro.addEventListener('change', () => {
  if (temaGuardado() === 'auto') aplicarTema('auto');
});
