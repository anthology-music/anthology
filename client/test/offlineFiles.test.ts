import { afterEach, describe, expect, it, vi } from 'vitest';

import { offlineFiles } from '@/platform/desktopOffline';
import { webPlatform } from '@/platform/platform';

const invoke = vi.hoisted(() => vi.fn());
const listen = vi.hoisted(() => vi.fn());
vi.mock('@tauri-apps/api/core', () => ({ invoke }));
vi.mock('@tauri-apps/api/event', () => ({ listen }));

type Listener = (event: { payload: unknown }) => void;

const account = '8f14e45f-ceea-467f-a1e1-1f2a3b4c5d6e';
const list = { tracks: { [account]: { stored: `${account}-original` } }, covers: [] };

describe('offline files', () => {
  afterEach(() => {
    invoke.mockReset();
    listen.mockReset();
  });

  it('are not there in the web client', () => {
    expect(webPlatform.offlineFiles).toBeNull();
  });

  it.each([
    ['offline_address', () => offlineFiles.address(), []],
    ['offline_refresh', () => offlineFiles.refresh(), []],
    ['offline_list', () => offlineFiles.list(), []],
    ['offline_cancel', () => offlineFiles.cancel('a'), [{ name: 'a' }]],
    ['offline_remove', () => offlineFiles.remove(['a']), [{ playing: ['a'] }]],
    ['offline_free_space', () => offlineFiles.freeSpace(), []],
    ['offline_clear', () => offlineFiles.clear(), []],
    ['offline_account_list_get', () => offlineFiles.accountList(account), [{ account }]],
    [
      'offline_account_list_set',
      () => offlineFiles.setAccountList(account, list),
      [{ account, list }],
    ],
    ['offline_other_lists_remove', () => offlineFiles.removeOtherLists(account), [{ account }]],
    ['offline_outbox_get', () => offlineFiles.outbox(account), [{ account }]],
    [
      'offline_outbox_set',
      () => offlineFiles.setOutbox(account, null),
      [{ account, outbox: null }],
    ],
  ])('call the command %s and hand on its answer', async (command, call, args) => {
    invoke.mockResolvedValue('answer');

    await expect(call()).resolves.toBe('answer');

    expect(invoke.mock.calls).toEqual([[command, ...args]]);
  });

  it('report the progress of their own download only', async () => {
    let listener: Listener = () => undefined;
    const unlisten = vi.fn();
    listen.mockImplementation((_event: string, added: Listener) => {
      listener = added;
      return Promise.resolve(unlisten);
    });
    invoke.mockImplementation(() => {
      listener({ payload: { name: 'other', received: 1, total: 2 } });
      listener({ payload: { name: 'a', received: 3, total: 4 } });
      return Promise.resolve();
    });
    const progress = vi.fn();

    await offlineFiles.download('a', '/api/v1/media/a', progress);

    expect(listen).toHaveBeenCalledWith('offline-progress', expect.any(Function));
    expect(invoke.mock.calls).toEqual([
      ['offline_download', { name: 'a', path: '/api/v1/media/a' }],
    ]);
    expect(progress.mock.calls).toEqual([[3, 4]]);
    expect(unlisten).toHaveBeenCalledOnce();
  });

  it('stop listening when a download fails', async () => {
    const unlisten = vi.fn();
    listen.mockResolvedValue(unlisten);
    invoke.mockRejectedValue({ code: 'disk_full' });

    await expect(offlineFiles.download('a', '/api/v1/media/a')).rejects.toEqual({
      code: 'disk_full',
    });

    expect(unlisten).toHaveBeenCalledOnce();
  });
});
