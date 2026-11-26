import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 18742,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:18741' },
  },
})
