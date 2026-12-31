// Builds the client for the Android app and copies it into the Capacitor project
// (src-capacitor/, whose packages have to be installed with `npm ci`). `--proof` adds what
// tools/android-check drives.
import { execFileSync } from 'node:child_process';
import { copyFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const client = fileURLToPath(new URL('..', import.meta.url));
const capacitor = fileURLToPath(new URL('../src-capacitor', import.meta.url));
const env = {
  ...process.env,
  ANTHOLOGY_TARGET: 'android',
  ANTHOLOGY_PROOF: process.argv.includes('--proof') ? '1' : '0',
};

execFileSync('pnpm', ['exec', 'quasar', 'build'], { cwd: client, env, stdio: 'inherit' });
// Only the app can have a web view that is too old for the interface.
copyFileSync(`${capacitor}/old-web-view.html`, `${client}/dist/android/old-web-view.html`);
execFileSync('npx', ['--no-install', 'cap', 'copy', 'android'], {
  cwd: capacitor,
  env,
  stdio: 'inherit',
});
