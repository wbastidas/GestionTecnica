// Copia las fuentes "72" de SAP desde node_modules a public/fonts y genera src/fuentes.css.
// Así la aplicación no depende de un CDN externo (CSP estricta y uso sin conexión).
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';

const require = createRequire(import.meta.url);
const base = dirname(require.resolve('@ui5/webcomponents-base/package.json'));
const css = readFileSync(join(base, 'dist/FontFace.css'), 'utf8');
const origenFuentes = join(dirname(require.resolve('@sap-theming/theming-base-content/package.json')), 'content/Base/baseLib/baseTheme/fonts');
const destino = new URL('../public/fonts/', import.meta.url).pathname;
mkdirSync(destino, { recursive: true });
const archivos = new Set();
const local = css.replace(/url\((?:https?:)?[^)]*\/fonts\/([\w-]+\.woff2?)\)/g, (_, n) => { archivos.add(n); return `url(/fonts/${n})`; });
for (const n of archivos) {
  const o = join(origenFuentes, n);
  if (existsSync(o)) copyFileSync(o, join(destino, n));
  else console.warn('Fuente no encontrada:', n);
}
writeFileSync(new URL('../src/fuentes.css', import.meta.url), '/* Generado por scripts/fuentes.mjs — no editar */\n' + local);
console.log(`Fuentes locales: ${archivos.size} archivos`);
