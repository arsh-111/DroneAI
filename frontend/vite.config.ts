import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Dev only: the browser talks to Vite; /api is proxied to the FastAPI server (same-origin in prod).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      // Override only when Vite runs in a container (see README "Windows App Control").
      '/api': { target: process.env.SENTINEL_API_PROXY ?? 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test-setup.ts'],
  },
})
