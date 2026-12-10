import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000', '/static': 'http://127.0.0.1:8000' } },
  build: {
    chunkSizeWarningLimit: 700,
    rollupOptions: { output: { manualChunks(id) {
      if (id.includes('/node_modules/three/')) return 'three';
      if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'react';
    } } },
  },
});
