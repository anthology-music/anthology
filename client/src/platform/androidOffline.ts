/**
 * Offline content of the Android app (change android-offline): the plugin `Offline`, whose files
 * and downloads live in the app's own process. The interface never downloads there itself; it
 * hands over an order.
 */
import type { OfflineAccountList, OfflineFiles, OfflineOrder, OfflineOrderState } from './platform';

/** The native plugin `Offline` as it crosses the bridge of Capacitor. */
export interface OfflinePlugin {
  address(): Promise<{ address: string }>;
  list(): ReturnType<OfflineFiles['list']>;
  remove(options: { playing: string[] }): Promise<void>;
  freeSpace(): Promise<{ bytes: number }>;
  clear(): Promise<void>;
  accountList(options: { account: string }): Promise<{ list?: string }>;
  setAccountList(options: { account: string; list: string }): Promise<void>;
  removeOtherLists(options: { account: string }): Promise<void>;
  outbox(options: { account: string }): Promise<{ outbox?: string }>;
  setOutbox(options: { account: string; outbox?: string }): Promise<void>;
  order(options: { order: OfflineOrder; resume: boolean }): Promise<void>;
  orderState(): Promise<{ state?: OfflineOrderState }>;
  setPreferStored(options: { account: string; prefer: boolean }): Promise<void>;
  askNotifications(): Promise<{ granted: boolean }>;
  addListener(
    name: 'order',
    listener: (event: { state?: OfflineOrderState }) => void,
  ): Promise<{ remove(): Promise<void> }>;
}

export function androidOffline(plugin: OfflinePlugin): OfflineFiles {
  // The plugin's answers carry nothing where nothing is asked for.
  const done = async (call: Promise<void>): Promise<void> => {
    await call;
  };
  const unused = () =>
    Promise.reject(Object.assign(new Error('the app downloads by its order'), { code: 'busy' }));
  return {
    address: async () => (await plugin.address()).address,
    // The web view follows the system's network by itself.
    refresh: () => Promise.resolve(),
    list: () => plugin.list(),
    download: unused,
    cancel: () => Promise.resolve(),
    remove: (playing) => done(plugin.remove({ playing })),
    freeSpace: async () => (await plugin.freeSpace()).bytes,
    clear: () => done(plugin.clear()),
    accountList: async (account) => {
      const { list } = await plugin.accountList({ account });
      return list ? (JSON.parse(list) as OfflineAccountList) : null;
    },
    setAccountList: (account, list) =>
      done(plugin.setAccountList({ account, list: JSON.stringify(list) })),
    removeOtherLists: (account) => done(plugin.removeOtherLists({ account })),
    outbox: async (account) => {
      const { outbox } = await plugin.outbox({ account });
      return outbox ? (JSON.parse(outbox) as unknown) : null;
    },
    setOutbox: (account, outbox) =>
      done(
        plugin.setOutbox({
          account,
          ...(outbox === null ? {} : { outbox: JSON.stringify(outbox) }),
        }),
      ),
    setPreferStored: (account, prefer) => done(plugin.setPreferStored({ account, prefer })),
    askNotifications: () => plugin.askNotifications(),
    order: (order, resume) => done(plugin.order({ order, resume })),
    orderState: async () => (await plugin.orderState()).state ?? null,
    onOrder: async (changed) => {
      const listener = await plugin.addListener('order', ({ state }) => {
        if (state) changed(state);
      });
      return () => void listener.remove();
    },
  };
}
