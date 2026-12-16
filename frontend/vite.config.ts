import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    // Cloudflare Tunnel hostname for owner-only remote access.
    allowedHosts: ['quant.tiantianhuzhu.top'],
    proxy: {
      '/api': 'http://api:8000',
      '/health': 'http://api:8000',
      '/ready': 'http://api:8000',
    },
  },
})
