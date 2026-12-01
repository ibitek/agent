import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Changes with every build, so the long-cached vendor bundles in /vendor are fetched again after a deploy.
  define: { __BUILD_ID__: JSON.stringify(Date.now().toString(36)) },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: process.env.SYNVIO_DEV_API || 'http://127.0.0.1:8000', changeOrigin: false } },
  },
})