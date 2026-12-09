import { defineConfig, devices } from '@playwright/test'

// e2e contra la app real (API + frontend compilado) con una BD demo nueva en un directorio
// temporal: scripts/e2e_server.py. Antes: `npm run build` (sirve src/kairos/static).
const PORT = Number(process.env.E2E_PORT ?? 8110)
const python = process.env.E2E_PYTHON ?? (process.platform === 'win32' ? String.raw`.venv\Scripts\python.exe` : '.venv/bin/python')
// En local se usa Edge (ya instalado); en CI, el Chromium que instala Playwright.
const channel = process.env.CI ? undefined : (process.env.E2E_CHANNEL ?? 'msedge')

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false, // una sola BD: los tests escriben en ella
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    colorScheme: 'dark',
    locale: 'es-ES',
    timezoneId: 'Europe/Madrid',
    trace: 'retain-on-failure',
    channel,
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], channel, viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'], channel } },
  ],
  webServer: {
    command: `${python} scripts/e2e_server.py`,
    cwd: '..',
    url: `http://127.0.0.1:${PORT}/api/health`,
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
    env: { E2E_PORT: String(PORT) },
  },
})
