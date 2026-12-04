import { defineConfig, devices } from '@playwright/test'

// The tests answer the service's requests themselves, so they need no keys,
// no Supabase and no running service.
export default defineConfig({
  testDir: 'tests',
  use: { baseURL: 'http://localhost:5199', ...devices['Desktop Chrome'] },
  // A built copy, because Vite refuses a second dev server while `npm run dev` is running.
  webServer: { command: 'npm run build && npx vite preview --port 5199 --strictPort', url: 'http://localhost:5199', reuseExistingServer: false },
})
