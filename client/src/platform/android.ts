/** The Android app (change android-app): what Capacitor and the app's own plugins do. */
import { registerPlugin } from '@capacitor/core';

import { androidBack } from './androidBack';
import { androidLink } from './androidLink';
import { androidOffline, type OfflinePlugin } from './androidOffline';
import { androidPlayer, type PlayerPlugin } from './androidPlayer';
import { androidSaving } from './androidSave';
import { confirmByWebEngine } from './nativeCheck';
import { androidUpdate, type UpdatePlugin } from './androidUpdate';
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
  check(options: { address: string }): Promise<ServerCheck>;
  localNetworkMissing(): Promise<{ missing: boolean }>;
  localNetworkAllowed(): Promise<{ allowed: boolean }>;
  allowLocalNetwork(): Promise<{ allowed: boolean }>;
  openSettings(): Promise<void>;
}

/** The refresh token, encrypted with a key of the Android Keystore. */
interface SignInPlugin {
  get(): Promise<{ value?: string; available: boolean }>;
  set(options: { value: string }): Promise<{ kept: boolean }>;
  delete(): Promise<void>;
  renew(): Promise<{ status: number; body: string }>;
}

export async function androidPlatform(): Promise<Platform> {
  const native = registerPlugin<ServerPlugin>('Server');
  const signIn = registerPlugin<SignInPlugin>('SignIn');
  const player = registerPlugin<PlayerPlugin>('Player');
  const update = registerPlugin<UpdatePlugin>('Update');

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
    check: async (address) => confirmByWebEngine(await native.check({ address })),
    clearWebData: () => native.clearWebData(),
    localNetwork: {
      missing: async () => (await native.localNetworkMissing()).missing,
      allowed: async () => (await native.localNetworkAllowed()).allowed,
      allow: async () => (await native.allowLocalNetwork()).allowed,
      openSettings: () => native.openSettings(),
    },
  };
  const device = await native.deviceInfo();
  // The bridge is asynchronous and `hello` is not: read once.
  const { formats } = await player.formats();
  const appPlayer = androidPlayer(player, formats);
  const { storage, kept } = await nativeSessionStorage(record, {
    get: async () => {
      const stored = await signIn.get();
      return { value: stored.value ?? null, available: stored.available };
    },
    set: async (value) => (await signIn.set({ value })).kept,
    delete: () => signIn.delete(),
  });

  // Only in the build that tools/android-check drives.
  if (import.meta.env.ANTHOLOGY_PROOF) {
    void import('./androidProof').then(({ startProof }) => startProof(appPlayer));
  }

  return {
    ...webPlatform,
    serverBase: () => server?.url ?? '',
    choosesServer: true,
    server: control,
    player: appPlayer,
    // Until the app plays offline content too (change android-offline), only the build that
    // tools/android-check drives offers it.
    offlineFiles: import.meta.env.ANTHOLOGY_PROOF
      ? androidOffline(registerPlugin<OfflinePlugin>('Offline'))
      : null,
    appLink: androidLink,
    appUpdate: androidUpdate(update),
    back: androidBack,
    volumeControl: false,
    handheld: true,
    appLicenses: import.meta.env.ANTHOLOGY_APP_LICENSES || null,
    // Put into the .apk by its build (app/build.gradle, LicenseTexts).
    appLicenseFiles: ['LICENSE', 'THIRD_PARTY_LICENSES.md', 'THIRD_PARTY_NOTICES.txt'].map(
      (name) => `/licenses/${name}`,
    ),
    sessionStorage: storage,
    signInKept: kept,
    renewSignIn: () => signIn.renew(),
    suspendsInBackground: true,
    describeDevice: () => ({
      name: device.name.slice(0, 128),
      type: 'mobile',
      platform: device.platform.slice(0, 128),
    }),
    confirmsSaving: true,
    ...androidSaving,
    // Without the route: a fresh start decides where to go.
    reload: () => {
      history.replaceState(null, '', location.pathname);
      location.reload();
    },
  };
}
