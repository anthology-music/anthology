// Runs Quasar for the desktop app: `tauri dev` and `tauri build` call it (tauri.conf.json). A
// script, because setting a variable in a command differs between the systems.
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const command = process.argv[2];
if (command !== 'dev' && command !== 'build') throw new Error('expected "dev" or "build"');
const result = spawnSync('pnpm', ['exec', 'quasar', command], {
  cwd: fileURLToPath(new URL('..', import.meta.url)),
  env: { ...process.env, ANTHOLOGY_TARGET: 'desktop' },
  stdio: 'inherit',
  // Windows finds pnpm only through the shell.
  shell: process.platform === 'win32',
});
process.exit(result.status ?? 1);
