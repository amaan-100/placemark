import { defineConfig, loadEnv, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

/**
 * Social platforms will not read a relative path for `og:image`, so the
 * absolute origin has to be baked into the built HTML. One variable changes
 * every tag: set `VITE_SITE_URL` in the deployment environment and the
 * preview card, the touch icon and the canonical URL all follow.
 */
function siteUrl(siteUrl: string): Plugin {
  return {
    name: 'placemark-site-url',
    enforce: 'post',
    transformIndexHtml(html) {
      return html.replaceAll('%SITE_URL%', siteUrl);
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const site = (env.VITE_SITE_URL || 'https://place-mark.vercel.app').replace(/\/+$/, '');

  return {
    plugins: [react(), tailwindcss(), siteUrl(site)],
    server: {
      host: '127.0.0.1',
      port: 5173,
    },
  };
});
