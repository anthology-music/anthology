/** The packages of the apps as the server offers them (spec: client-apps). */
import type { Schemas } from '@anthology/api-types';

import type { detectSystem } from '@/platform/device';

export type Apps = Schemas['AppsOut'];
export type AppPackage = Schemas['PackageOut'];
export type Authority = Schemas['AuthorityOut'];

/** The package types a Linux user chooses between. */
export const LINUX_PACKAGES = ['linux-deb', 'linux-rpm'] as const;

/** The package of the Android app. */
export const ANDROID_APK = 'android-apk';

/** The package of a system; null if the system has none, or the user has to choose. */
export function preferredPackage(
  system: ReturnType<typeof detectSystem>,
  linux: string | null,
): string | null {
  if (system === 'Windows') return 'windows-nsis';
  if (system === 'macOS') return 'macos-dmg';
  if (system === 'Android') return ANDROID_APK;
  return system === 'Linux' ? linux : null;
}

/** Packages the interface has a name for; others show their ID. */
export const NAMED_PACKAGES = ['linux-deb', 'linux-rpm', 'windows-nsis', 'macos-dmg', ANDROID_APK];

/** Reasons of the server the interface explains; others read as a general failure. */
export const REASONS = [
  'unreachable',
  'not_available_yet',
  'redirect_refused',
  'too_large',
  'no_space',
  'not_listed',
  'check_failed',
  'other_version',
  'unknown_format',
  'unreadable',
  'switched_off',
  'failed',
];
