import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // host: true -> lắng nghe 0.0.0.0, cho phép máy khác trong LAN truy cập
    host: true,
    port: 5174,
    strictPort: true,
    // Backend ai-search-agent chưa bật CORS nên đi qua proxy: /api/ask -> http://localhost:8001/ask
    proxy: {
      '/api': {
        target: process.env.VITE_API_TARGET ?? 'http://localhost:8001',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
