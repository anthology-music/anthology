/** The Android app (change android-app): what Capacitor and the app's own plugins do. */
import { registerPlugin } from '@capacitor/core';

import { setAudioFactory } from '@/features/playback/audio';

import { AndroidAudio, type PlayerBridge } from './androidAudio';
import { nativeSessionStorage, type ServerRecord } from './nativeStorage';
import {
  type Platform,
  type ServerCheck,
  type ServerControl,
  type StoredServer,
  webPlatform,
} from './platform';

interface ServerPlugin {
  get(): Promise<{ server?: StoredServer }>;
  set(options: { server: StoredServer | null }): Promise<void>;
  deviceInfo(): Promise<{ name: string; platform: string }>;
  clearWebData(): Promise<void>;
}

interface SignInPlugin {
  get(): Promise<{ value?: string }>;
  set(options: { value: string }): Promise<void>;
  delete(): Promise<void>;
}

type FormatsPlugin = PlayerBridge & { formats(): Promise<{ formats: string[] }> };

const CHECK_TIMEOUT_MS = 10_000;

/** A minimal check; the rules of the desktop app's follow with pull request 2. */
async function checkServer(address: string): Promise<ServerCheck> {
  const named = address.includes('://') ? [address] : [`https://${address}`, `http://${address}`];
  for (const candidate of named) {
    let url: URL;
    try {
      url = new URL(candidate);
    } catch {
      return { outcome: 'invalid_address', url: null, encrypted: false, version: null };
    }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') {
      return { outcome: 'invalid_address', url: null, encrypted: false, version: null };
    }
    const health = await fetch(`${url.origin}/api/v1/health`, {
      redirect: 'error',
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    })
      .then((response) => (response.ok ? (response.json() as Promise<unknown>) : null))
      .catch(() => null);
    const version = (health as { version?: unknown } | null)?.version;
    if (typeof version === 'string') {
      return { outcome: 'ok', url: url.origin, encrypted: url.protocol === 'https:', version };
    }
  }
  return { outcome: 'unreachable', url: null, encrypted: false, version: null };
}

export async function androidPlatform(): Promise<Platform> {
  const native = registerPlugin<ServerPlugin>('Server');
  const signIn = registerPlugin<SignInPlugin>('SignIn');
  const player = registerPlugin<FormatsPlugin>('Player');

  // Capacitor hands a call on before it has noted which document asked, so after a reload the
  // answer to the first call can go to the document before. Nothing may wait for that one.
  void native.get();
  let server = (await native.get()).server ?? null;
  const record: ServerRecord = {
    current: () => server,
    save: async (next) => {
      await native.set({ server: next });
      server = next;
    },
  };
  const control: ServerControl = {
    ...record,
    check: checkServer,
    clearWebData: () => native.clearWebData(),
  };
  const device = await native.deviceInfo();
  // The bridge is asynchronous and `canPlayType` is not: read once.
  const formats = new Set((await player.formats()).formats);
  let audio: AndroidAudio | null = null;
  const nativeAudio = () => (audio ??= new AndroidAudio(player, formats));
  setAudioFactory(nativeAudio);
  const { storage, kept } = await nativeSessionStorage(record, {
    // In the memory of the app's process until the Keystore (pull request 2).
    get: async () => ({ value: (await signIn.get()).value ?? null, available: false }),
    set: async (value) => {
      await signIn.set({ value });
      return false;
    },
    delete: () => signIn.delete(),
  });

  // Only in the build that tools/android-check drives.
  if (import.meta.env.ANTHOLOGY_PROOF) {
    void import('./androidProof').then(({ startProof }) => startProof());
  }

  return {
    ...webPlatform,
    serverBase: () => server?.url ?? '',
    choosesServer: true,
    server: control,
    sessionStorage: storage,
    signInKept: kept,
    describeDevice: () => ({
      name: device.name.slice(0, 128),
      type: 'mobile',
      platform: device.platform.slice(0, 128),
    }),
    confirmsSaving: true,
    // Saving through the system's dialog follows with pull request 2.
    saveUrl: () => Promise.resolve('failed'),
    saveBlob: () => Promise.resolve('failed'),
    // Without the route: a fresh start decides where to go.
    reload: () => {
      history.replaceState(null, '', location.pathname);
      location.reload();
    },
  };
}
