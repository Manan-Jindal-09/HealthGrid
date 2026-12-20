/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // In development the browser calls same-origin /api and Vite forwards it to
  // FastAPI, so no CORS round trip is needed. See frontend/.env.example.
  const proxyTarget = env.VITE_DEV_PROXY_TARGET || 'http://127.0.0.1:8000'

  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        // ws: true forwards the /api/ws WebSocket upgrade (Stage 5) to FastAPI.
        '/api': { target: proxyTarget, changeOrigin: true, ws: true },
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      // Lazy-loaded routes are compiled on first use, which can take a few seconds.
      testTimeout: 30000,
      // Parallel jsdom workers compete for CPU on a cold transform cache.
      maxWorkers: 4,
      css: false,
    },
  }
})
