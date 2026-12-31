/** The system's Back, handed on by the app's native side (BackPlugin.kt). */
import { registerPlugin, type PluginListenerHandle } from '@capacitor/core';

import type { AppBack } from './platform';

interface BackPlugin {
  leave(): Promise<void>;
  addListener(event: 'back', pressed: () => void): Promise<PluginListenerHandle>;
}

let registered: BackPlugin | undefined;
const native = () => (registered ??= registerPlugin<BackPlugin>('Back'));

export const androidBack: AppBack = {
  listen: async (pressed) => {
    await native().addListener('back', pressed);
  },
  leave: () => native().leave(),
};
