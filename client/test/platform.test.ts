import { afterEach, describe, expect, it, vi } from 'vitest';

const invoke = vi.hoisted(() => vi.fn());
vi.mock('@tauri-apps/api/core', () => ({ invoke }));

/** A fresh platform and services, as at the start of the client. */
async function start() {
  vi.resetModules();
  const { loadPlatform } = await import('@/platform/platform');
  await loadPlatform();
  const { getServices } = await import('@/services');
  const requests: string[] = [];
  vi.stubGlobal('fetch', (request: Request) => {
    requests.push(request.url);
    return Promise.resolve(Response.json({ required: false }));
  });
  const sockets: string[] = [];
  vi.stubGlobal('WebSocket', function (url: string) {
    sockets.push(url);
    return { close: () => undefined, send: () => undefined };
  });
  // The session, the typed API and the live connection, which take the base separately.
  await getServices().session.setupRequired();
  await getServices().api.GET('/api/v1/health');
  getServices().sync.connection.start();
  getServices().sync.connection.stop();
  return { requests, sockets };
}

describe('platform', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    invoke.mockReset();
  });

  it.each([
    ['http://192.0.2.10:8400', 'ws://192.0.2.10:8400'],
    ['https://music.example.org', 'wss://music.example.org'],
  ])('gives the services of the desktop app the stored server %s', async (server, live) => {
    vi.stubEnv('ANTHOLOGY_DESKTOP', '1');
    vi.stubEnv('DEV', false);
    invoke.mockImplementation((command: string) =>
      Promise.resolve(
        {
          server_get: { url: server, deviceId: null, insecureConfirmed: true },
          device_info: { name: 'studio-pc', platform: 'Linux' },
          secret_get: { value: null, available: true },
        }[command],
      ),
    );

    const { requests, sockets } = await start();

    expect(requests).toEqual([`${server}/api/v1/setup`, `${server}/api/v1/health`]);
    expect(sockets).toEqual([`${live}/api/v1/ws`]);
  });

  it('keeps the addresses of the web client relative and calls nothing native', async () => {
    vi.resetModules();
    const { loadPlatform, platform } = await import('@/platform/platform');
    await loadPlatform();
    const { serverUrl, webSocketUrl } = await import('@/platform/address');

    expect(platform().serverBase()).toBe('');
    expect(platform().choosesServer).toBe(false);
    expect(platform().server).toBeNull();
    expect(serverUrl('/api/v1/media/x?sig=1')).toBe('/api/v1/media/x?sig=1');
    expect(webSocketUrl('/api/v1/ws')).toBe(`ws://${location.host}/api/v1/ws`);
    expect(invoke).not.toHaveBeenCalled();
  });
});
