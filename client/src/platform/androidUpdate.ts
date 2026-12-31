/** The Android app's update of itself (change android-app, decision 9): the plugin `Update`. */
import type { PluginListenerHandle } from '@capacitor/core';

import type { AppUpdate } from './platform';

export interface UpdatePlugin {
  state(): ReturnType<AppUpdate['state']>;
  /** Downloads and checks; without `version` there is nothing newer. */
  download(options: { token: string }): Promise<{ version?: string }>;
  /** Answers only if nothing is installed: an installation ends the app. */
  install(): Promise<void>;
  allowInstalls(): Promise<void>;
  addListener(
    name: 'progress',
    listener: (progress: { received: number; total?: number }) => void,
  ): Promise<PluginListenerHandle>;
}

export function androidUpdate(native: UpdatePlugin): AppUpdate {
  return {
    state: () => native.state(),
    download: async (token, progress) => {
      const handle = await native.addListener('progress', ({ received, total }) =>
        progress(received, total ?? null),
      );
      try {
        const { version } = await native.download({ token });
        return version ? { version } : null;
      } finally {
        await handle.remove();
      }
    },
    install: () => native.install(),
    allowInstalls: () => native.allowInstalls(),
    systemAsks: true,
    asksForSignIn: false,
  };
}
