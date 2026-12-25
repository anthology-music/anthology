import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vitest/config';

/**
 * The WebDriver test of the built desktop app against the real server (`pnpm e2e:desktop`).
 * It needs a display, a session bus, an unlocked Secret Service, a sound server, `tauri-driver`
 * and uv: see session.sh, which provides them in the container of tools/desktop-check.
 */
export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)),
  test: {
    environment: 'node',
    include: ['**/*.e2e.ts'],
    testTimeout: 120_000,
    hookTimeout: 300_000,
    fileParallelism: false,
    // The steps build on each other.
    bail: 1,
    retry: 0,
  },
});
