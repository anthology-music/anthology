// Quasar CLI configuration: https://v2.quasar.dev/quasar-cli-vite/quasar-config-file
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { defineConfig } from '#q-app';

import { appLicenses } from './scripts/app-licenses';

// The design tokens are the single source of the colours (docs/design/README.md).
const tokens = readFileSync(
  fileURLToPath(new URL('../docs/design/tokens.css', import.meta.url)),
  'utf8',
);

function token(name: string): string {
  const match = tokens.match(new RegExp(`--${name}:\\s*([^;]+);`));
  if (!match?.[1]) throw new Error(`design token --${name} not found`);
  return match[1].trim();
}

// The desktop app's build (src-tauri/, ADR 0025); everything else builds the web client.
const desktop = process.env.ANTHOLOGY_TARGET === 'desktop';
// The app shows the licenses of its own components; the server's list does not cover them.
const licenses = desktop
  ? appLicenses(
      readFileSync(fileURLToPath(new URL('../THIRD_PARTY_LICENSES.md', import.meta.url)), 'utf8'),
    )
  : '';

export default defineConfig(() => ({
  // `platform` first: `auth` creates the services, which need the server's address.
  boot: ['platform', 'i18n', 'auth'],
  css: ['app.css'],
  extras: ['material-icons'],
  build: {
    target: { browser: ['es2022', 'firefox115', 'chrome115', 'safari16'] },
    typescript: {
      strict: true,
      vueShim: true,
      // Rust's build output contains generated scripts.
      extendTsConfig(config) {
        config.exclude?.push('./../src-tauri');
      },
    },
    defineEnv: { ANTHOLOGY_DESKTOP: desktop, ANTHOLOGY_APP_LICENSES: licenses },
    // The app loads files from its bundle, where no server answers routes; its output must not
    // replace the web client's, which the server image ships.
    vueRouterMode: desktop ? 'hash' : 'history',
    ...(desktop ? { distDir: 'dist/desktop' } : {}),
  },
  devServer: {
    open: false,
    // The Python server (uvicorn on port 8400) serves REST and the WebSocket.
    proxy: {
      '/api': { target: process.env.ANTHOLOGY_API_URL ?? 'http://localhost:8400', ws: true },
    },
  },
  framework: {
    config: {
      dark: true,
      brand: {
        primary: token('color-accent'),
        secondary: token('color-accent-strong'),
        accent: token('color-accent'),
        dark: token('color-bg'),
        'dark-page': token('color-bg'),
        positive: token('color-status-ok'),
        negative: token('color-status-error'),
        info: token('color-status-running'),
        warning: token('color-status-warning'),
      },
    },
    plugins: [],
  },
  animations: [],
}));
