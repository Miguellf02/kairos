import { fileURLToPath, URL } from 'node:url'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'
import { defineConfig } from 'vite'
import { BRAND } from './src/brand.ts'

// index.html usa %VITE_BRAND_NAME% / %VITE_BRAND_DESCRIPTION%: el nombre vive solo en brand.ts.
process.env.VITE_BRAND_NAME = BRAND.name
process.env.VITE_BRAND_DESCRIPTION = BRAND.description
process.env.VITE_BRAND_BACKGROUND = BRAND.background

// El build va directo a src/kairos/static para que FastAPI lo sirva (un solo proceso/puerto).
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'autoUpdate',
      injectRegister: 'auto',
      includeAssets: ['favicon.svg', 'favicon.ico', 'icons/apple-touch-icon.png'],
      manifest: {
        name: BRAND.name,
        short_name: BRAND.name,
        description: BRAND.description,
        lang: 'es',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        orientation: 'portrait',
        background_color: BRAND.background,
        theme_color: BRAND.background,
        icons: [
          { src: '/icons/icon-192.png?v=k2', sizes: '192x192', type: 'image/png' },
          { src: '/icons/icon-512.png?v=k2', sizes: '512x512', type: 'image/png' },
          { src: '/icons/maskable-512.png?v=k2', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
        shortcuts: [
          { name: 'Añadir comida', url: '/log/comida' },
          { name: 'Registrar peso', url: '/log/peso' },
        ],
      },
      workbox: {
        // La API nunca se cachea: los datos siempre frescos. Solo el shell de la app.
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [/^\/api\//],
        globPatterns: ['**/*.{js,css,html,svg,png,woff2}'],
        cleanupOutdatedCaches: true,
      },
    }),
  ],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: {
    outDir: '../src/kairos/static',
    emptyOutDir: true,
    rolldownOptions: {
      output: {
        advancedChunks: {
          groups: [
            // recharts no tiene grupo propio: solo lo importa Progreso (carga diferida) y así
            // queda en su chunk. Un grupo manual lo mezclaba con helpers compartidos y se precargaba.
            { name: 'react', test: /node_modules[\\/](react|react-dom|react-router|scheduler)[\\/]/ },
          ],
        },
      },
    },
  },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
