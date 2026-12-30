import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vitest/config';

/**
 * The test of the installed Android app in an emulator (`pnpm e2e:android`). It needs a booted
 * emulator with the proof build installed, uv and FFmpeg: tools/android-check/linux.sh
 * provides them in its container.
 */
export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)),
  test: {
    environment: 'node',
    include: ['proof.e2e.ts'],
    testTimeout: 900_000,
    hookTimeout: 900_000,
    fileParallelism: false,
    retry: 0,
  },
});
