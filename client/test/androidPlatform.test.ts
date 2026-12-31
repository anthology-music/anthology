/** How the Android app starts (platform/android.ts). */
import { describe, expect, it, vi } from 'vitest';

import { androidPlatform } from '@/platform/android';

const SERVER = { url: 'https://music.example.org', insecureConfirmed: false, deviceId: null };

const asked = vi.hoisted(() => ({ server: 0 }));

vi.mock('@capacitor/core', () => ({
  registerPlugin: (name: string) =>
    ({
      Server: {
        // As after a reload: the answer to the first call never arrives.
        get: () => (asked.server++ ? Promise.resolve({ server: SERVER }) : new Promise(() => {})),
        deviceInfo: () => Promise.resolve({ name: 'Phone', platform: 'Android 17' }),
      },
      SignIn: { get: () => Promise.resolve({}) },
      Player: { formats: () => Promise.resolve({ formats: [] }) },
    })[name],
}));

describe('the start of the Android app', () => {
  it('does not depend on the answer to its first native call', async () => {
    const platform = await androidPlatform();

    expect(platform.serverBase()).toBe(SERVER.url);
  });

  it('carries the licenses that the build put into the app', async () => {
    vi.stubEnv('ANTHOLOGY_APP_LICENSES', '## 4. Android app');
    asked.server = 1;

    const platform = await androidPlatform();

    expect(platform.appLicenses).toBe('## 4. Android app');
  });
});
