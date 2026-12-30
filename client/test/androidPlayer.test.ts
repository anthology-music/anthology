/** The bridge to the Android app's player (platform/androidPlayer.ts). */
import { describe, expect, it, vi } from 'vitest';

import { androidPlayer, type PlayerPlugin } from '@/platform/androidPlayer';

import { holding } from './fakePlayer';

function plugin() {
  const calls: unknown[][] = [];
  const bridge = new Proxy(
    {},
    {
      get: (_target, name: string) => (options?: unknown) => {
        calls.push(options === undefined ? [name] : [name, options]);
        return Promise.resolve({});
      },
    },
  );
  return { bridge: bridge as PlayerPlugin, calls };
}

describe('the bridge to the player', () => {
  it('passes each member to the plugin with its options', async () => {
    const { bridge, calls } = plugin();
    const player = androidPlayer(bridge, ['aac']);

    await player.start('https://music.example.org', 'user-1', 'ticket');
    await player.hold();
    await player.release();
    await player.sync(true);
    await player.play();
    await player.pause();
    await player.seek(1_200.4);
    await player.next();
    await player.previous();
    await player.clear();

    expect(calls).toEqual([
      ['start', { server: 'https://music.example.org', account: 'user-1', ticket: 'ticket' }],
      ['hold'],
      ['release'],
      ['sync', { play: true }],
      ['play'],
      ['pause'],
      ['seek', { positionMs: 1_200 }],
      ['next'],
      ['previous'],
      ['clear'],
    ]);
    expect(player.formats).toEqual(['aac']);
  });

  it('answers with the snapshot and passes on its changes', async () => {
    const listened = vi.fn();
    const addListener = vi.fn(() => Promise.resolve({}));
    const player = androidPlayer(
      { snapshot: () => Promise.resolve(holding()), addListener } as unknown as PlayerPlugin,
      [],
    );

    await player.listen(listened);

    expect(await player.snapshot()).toEqual(holding());
    expect(addListener).toHaveBeenCalledWith('change', listened);
  });
});
