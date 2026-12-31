/** The main navigation: in the drawer of a wide window, as tabs on a narrow one. */
export const navigation = [
  { name: 'streaming', icon: 'cloud_download' },
  { name: 'local', icon: 'library_music' },
  { name: 'works', icon: 'queue_music' },
  { name: 'review', icon: 'fact_check', editors: true },
  { name: 'conflicts', icon: 'compare_arrows', editors: true },
  { name: 'offline', icon: 'offline_pin' },
  { name: 'settings', icon: 'settings' },
  ...(import.meta.env.DEV ? [{ name: 'demo', icon: 'science' } as const] : []),
] as const;

export type NavigationItem = (typeof navigation)[number];
