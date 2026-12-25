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
  // The session and the typed API, which take the base separately.
  await getServices().session.setupRequired();
  await getServices().api.GET('/api/v1/health');
  return requests;
}

describe('platform', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    invoke.mockReset();
  });

  it('gives the services of the desktop app the stored server as their base', async () => {
    vi.stubEnv('ANTHOLOGY_DESKTOP', '1');
    vi.stubEnv('DEV', false);
    invoke.mockResolvedValue('http://192.0.2.10:8400');

    expect(await start()).toEqual([
      'http://192.0.2.10:8400/api/v1/setup',
      'http://192.0.2.10:8400/api/v1/health',
    ]);
    expect(invoke).toHaveBeenCalledWith('server_get');
  });

  it('keeps the addresses of the web client relative and calls nothing native', async () => {
    vi.resetModules();
    const { loadPlatform, platform } = await import('@/platform/platform');
    await loadPlatform();

    expect(platform().serverBase()).toBe('');
    expect(invoke).not.toHaveBeenCalled();
  });
});
