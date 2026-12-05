import { defineConfig, loadEnv } from 'vite';
import { whatsNew } from './plugins/whats-new.ts';
import { preloadFonts } from './plugins/preload-fonts.ts';

export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, process.cwd(), 'VITE_'), ...process.env };
  const target = env.VITE_API_PROXY || 'http://localhost:8000';
  // TripleTrail's map API, which the browser reads under /tt/{env}/ (TripleTrail runs with
  // --base-path /tt, as in docker-compose.yml and nginx.conf).
  const tt = env.VITE_TT_PROXY || 'http://localhost:7878';
  const proxy = {
    '/api': { target, changeOrigin: true },
    '/tt': { target: tt, changeOrigin: true },
  };
  return {
    plugins: [whatsNew(), preloadFonts()],
    define: { __APP_VERSION__: JSON.stringify(process.env.APP_VERSION || process.env.npm_package_version || 'dev') },
    server: { proxy },
    preview: { proxy },
    build: { chunkSizeWarningLimit: 1500, manifest: true },
  };
});
