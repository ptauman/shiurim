import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The built page goes where the Python server serves it from (app/web/server.py), so running the server needs no Node.
export default defineConfig({
  plugins: [react()],
  base: '/page/',
  build: { outDir: '../app/web/page', emptyOutDir: true, chunkSizeWarningLimit: 1000 },
  // "npm run dev": the page reloads on every change, and talks to a server that is already running.
  server: { proxy: { '/api': 'http://127.0.0.1:3056' } },
})
