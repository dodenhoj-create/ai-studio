import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev-Server proxied /api auf das FastAPI-Backend (Port 8765)
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5174,
    allowedHosts: ['host.docker.internal', 'localhost', '127.0.0.1', 'aistudio-test.julyve.de'],
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8766',
        changeOrigin: true,
      },
    },
  },
})