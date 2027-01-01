/**
 * The Android app's rest in the background (spec: client-apps). A file of its own: an app that
 * an earlier test of the same file started may still ask the server once while time passes here.
 */
import 'fake-indexeddb/auto';

import { afterEach, describe, expect, it, vi } from 'vitest';

import { BACKGROUND_AFTER_MS } from '@/features/client-apps/background';

import { bridge, endApp, serving, show, signedInApp, start, URL } from './fakeAndroidApp';
import { network } from './fakeApp';
import { welcome } from './fakeSocket';

vi.mock('@capacitor/core', () => ({
  registerPlugin: (name: string) => bridge.android!.plugins[name],
}));

afterEach(endApp);

describe('in the background', () => {
  async function running() {
    // Not the ones the index of offline content needs.
    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
    });
    const net = network(serving());
    const android = signedInApp();
    const app = await start(android);
    const socket = net.sockets.at(-1)!;
    socket.open();
    await vi.advanceTimersByTimeAsync(0);
    socket.receive(welcome());
    await vi.advanceTimersByTimeAsync(0);
    const renewals = () => android.log.filter((entry) => entry === 'renew').length;
    return { net, android, app, socket, renewals };
  }

  // @scenario client-apps > Playback in the background > Return after a long time
  it('rests without music, and on return renews first and then connects', async () => {
    const { net, android, app, socket, renewals } = await running();

    show('hidden');
    await vi.advanceTimersByTimeAsync(BACKGROUND_AFTER_MS - 1_000);
    expect(socket.closedByClient).toBeNull();
    await vi.advanceTimersByTimeAsync(2_000);
    expect(socket.closedByClient).toBe(1000);

    const before = renewals();
    const sockets = net.sockets.length;
    // Hours: the access token is long over.
    await vi.advanceTimersByTimeAsync(5 * 3_600_000);
    expect(renewals()).toBe(before);
    expect(net.sockets).toHaveLength(sockets);

    const subscribed = socket.sent.filter((m) => m.type === 'subscribe').length;
    expect(subscribed).toBeGreaterThan(0);
    show('visible');
    await vi.advanceTimersByTimeAsync(0);

    // Renewed before the connection says who it is, then the lists ask for what changed.
    expect(renewals()).toBe(before + 1);
    expect(net.sockets).toHaveLength(sockets + 1);
    const next = net.sockets.at(-1)!;
    next.open();
    await vi.advanceTimersByTimeAsync(0);
    expect(android.log.filter((entry) => entry === 'renew')).toHaveLength(before + 1);
    expect(next.last('hello')).toBeDefined();
    next.receive(welcome());
    await vi.advanceTimersByTimeAsync(0);

    expect(app.services.sync.connection.state).toBe('live');
    expect(next.sent.filter((m) => m.type === 'subscribe')).toHaveLength(subscribed);
    expect(app.services.session.signedIn).toBe(true);
    expect(android.token).toMatch(/^device-1\.refresh-/);
  });

  it('does not rest while the user wants to hear something', async () => {
    const { android, socket } = await running();
    android.player.change({
      server: URL,
      account: 'user-1',
      entry: {
        id: '1',
        title: 'Held',
        artist: 'Nordlicht',
        album: 'Polarnacht',
        durationMs: 240_000,
        image: null,
      },
      wanted: true,
      ticket: true,
    });
    await vi.advanceTimersByTimeAsync(0);

    show('hidden');
    await vi.advanceTimersByTimeAsync(BACKGROUND_AFTER_MS * 3);

    expect(socket.closedByClient).toBeNull();
  });
});
