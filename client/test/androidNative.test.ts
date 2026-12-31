/** How the Android app's interface asks its own plugins for links, Back and saving. */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { androidBack } from '@/platform/androidBack';
import { androidLink } from '@/platform/androidLink';
import { androidSaving } from '@/platform/androidSave';

const native = vi.hoisted(() => ({
  link: null as { server: string; code: string } | null,
  result: 'saved',
  asked: [] as unknown[],
  listeners: new Map<string, (event: unknown) => void>(),
  removed: 0,
}));

vi.mock('@capacitor/core', () => ({
  registerPlugin: () => ({
    addListener: (event: string, listener: (event: unknown) => void) => {
      native.listeners.set(event, listener);
      return Promise.resolve({ remove: () => Promise.resolve(void native.removed++) });
    },
    take: () => Promise.resolve(native.link ? { link: native.link } : {}),
    leave: () => Promise.resolve(void native.asked.push('leave')),
    url: (file: { id: number }) => {
      native.asked.push(file);
      native.listeners.get('progress')!({ id: file.id + 1, name: 'other', received: 1 });
      native.listeners.get('progress')!({ id: file.id, name: 'mine (1).zip', received: 5 });
      return Promise.resolve({ result: native.result });
    },
    bytes: (file: unknown) => {
      native.asked.push(file);
      return native.result === 'error'
        ? Promise.reject(new Error('no'))
        : Promise.resolve({ result: native.result });
    },
  }),
}));

beforeEach(() => {
  native.asked = [];
  native.result = 'saved';
  native.removed = 0;
});

describe('the Android app', () => {
  it('saves a file of the server and follows only its own progress', async () => {
    const progress: unknown[] = [];

    const result = await androidSaving.saveUrl('/api/v1/media/x?sig=1', 'mine.zip', (p) =>
      progress.push(p),
    );

    expect(result).toBe('saved');
    expect(native.asked).toEqual([
      { id: expect.any(Number), path: '/api/v1/media/x?sig=1', name: 'mine.zip' },
    ]);
    expect(progress).toEqual([{ name: 'mine (1).zip', received: 5, total: null }]);
    expect(native.removed).toBe(1);
  });

  it('hands a file of the interface over as Base64, also a large one', async () => {
    const text = 'Frühling\n'.repeat(20_000);

    await androidSaving.saveBlob(new Blob([text]), 'list.m3u8');

    const { data, name } = native.asked[0] as { data: string; name: string };
    expect(name).toBe('list.m3u8');
    expect(Buffer.from(data, 'base64').toString('utf8')).toBe(text);
  });

  it('says that saving failed if the native side does', async () => {
    native.result = 'error';

    expect(await androidSaving.saveBlob(new Blob(['x']), 'x')).toBe('failed');
  });

  it('asks for the link when told that one came', async () => {
    const received = vi.fn();
    await androidLink.listen(received);
    expect(await androidLink.take()).toBeNull();

    native.link = { server: 'https://music.example.org', code: 'abc' };
    native.listeners.get('link')!({});

    expect(received).toHaveBeenCalledOnce();
    expect(await androidLink.take()).toEqual(native.link);
  });

  it('hands Back to the interface, which may leave the app', async () => {
    const pressed = vi.fn();
    await androidBack.listen(pressed);

    native.listeners.get('back')!({});
    await androidBack.leave();

    expect(pressed).toHaveBeenCalledOnce();
    expect(native.asked).toEqual(['leave']);
  });
});
