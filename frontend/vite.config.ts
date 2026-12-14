import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { VitePWA } from 'vite-plugin-pwa';

// La API se sirve en el mismo origen (/api) detrás de Nginx; en desarrollo se usa el proxy de Vite.
export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'prompt',
      injectRegister: false,
      includeAssets: ['icono.svg'],
      manifest: {
        name: 'Gestión Técnica — CNEL EP UN Milagro',
        short_name: 'Gestión Técnica',
        description: 'Gestión de activos y operaciones de distribución',
        lang: 'es-EC',
        theme_color: '#0070f2',
        background_color: '#f5f6f7',
        display: 'standalone',
        start_url: '/',
        icons: [
          { src: 'icono.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' },
          { src: 'icono-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'icono-512.png', sizes: '512x512', type: 'image/png', purpose: 'any maskable' },
        ],
      },
      workbox: {
        maximumFileSizeToCacheInBytes: 8 * 1024 * 1024,
        globPatterns: ['**/*.{js,css,html,svg,png,woff2,json}'],
        // Solo se precargan los textos y datos regionales en español; el resto de idiomas se descarga si se usa.
        manifestTransforms: [
          async (entradas) => ({
            manifest: entradas.filter((e) => {
              const n = e.url.split('/').pop() ?? '';
              const idioma = /^messagebundle_([a-zA-Z_]+)-/.exec(n)?.[1] ?? /^([a-z]{2,3}(?:_[A-Za-z]+)?)-[\w-]{8}\.js$/.exec(n)?.[1];
              return !idioma || idioma === 'es' || idioma.startsWith('es_');
            }),
            warnings: [],
          }),
        ],
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [/^\/api\//],
        runtimeCaching: [
          // Catálogos y red: se leen de caché si no hay señal (formularios de campo sin conexión)
          {
            urlPattern: ({ url }) =>
              /^\/api\/(catalogos|red\/(zonas|alimentadores|subestaciones)|cuadrillas|mis-ot|ot$|incidentes\/tipos|inventario|auth\/yo|transformadores\/\d+(\/(linea-tiempo|puntos))?$)/.test(url.pathname),
            handler: 'NetworkFirst',
            options: { cacheName: 'api-referencia', networkTimeoutSeconds: 5, expiration: { maxEntries: 200, maxAgeSeconds: 7 * 86400 } },
          },
        ],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: { '/api': { target: process.env.VITE_API ?? 'http://localhost:8000', changeOrigin: false } },
  },
  build: { chunkSizeWarningLimit: 4000, sourcemap: false },
});
