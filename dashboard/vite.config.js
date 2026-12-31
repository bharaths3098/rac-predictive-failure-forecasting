import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

const api = process.env.RAC_API || 'http://127.0.0.1:8080';

export default defineConfig({
  // relative asset paths: works from any sub-path (GitHub Pages project sites) and from the Rust service
  base: './',
  plugins: [svelte()],
  server: {
    port: 5173,
    proxy: {
      '/v1': api,
      '/health': api,
      '/metrics': api,
      '/results': api,
    },
  },
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 600 },
});
