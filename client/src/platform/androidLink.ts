/** Links `anthology://connect`, read by the app's native side (LinkPlugin.kt). */
import { registerPlugin, type PluginListenerHandle } from '@capacitor/core';

import type { AppLink } from './platform';

interface LinkPlugin {
  take(): Promise<{ link?: { server: string; code: string } }>;
  addListener(event: 'link', received: () => void): Promise<PluginListenerHandle>;
}

let registered: LinkPlugin | undefined;
const native = () => (registered ??= registerPlugin<LinkPlugin>('Link'));

export const androidLink: AppLink = {
  listen: async (received) => {
    await native().addListener('link', received);
  },
  take: async () => (await native().take()).link ?? null,
};
