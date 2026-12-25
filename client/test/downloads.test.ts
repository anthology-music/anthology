import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import DownloadNotice from '@/features/library/components/DownloadNotice.vue';
import { useDownloadStore } from '@/features/library/downloads';
import { setPlatform, webPlatform } from '@/platform/platform';
import PlayableTrackRow from '@/features/playback/components/PlayableTrackRow.vue';

import { desktopPlatform } from '@/platform/desktop';

import { bridge } from './fakeApp';
import { fakeNative, type SaveOutcome } from './fakeNative';
import { json } from './fakeServer';
import { fakeServices, mountWithApp } from './mount';

const track = {
  id: 't1',
  key: [],
  title: 'Treibeis',
  artist: 'Nordlicht',
  album: 'Polarnacht',
  album_artist: 'Nordlicht',
  release_id: 'r1',
  recording_id: 'rec1',
  disc_number: 1,
  track_number: 2,
  duration_ms: 9_000,
  format: 'flac',
  sample_rate_hz: 44_100,
  bit_depth: 16,
  bitrate_kbps: null,
  effective_quality: null,
  quality_status: null,
  source: null,
  source_short: null,
  retrieved_at: null,
};

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

const answer = (tagged: boolean, fileName: string) =>
  json({
    url: '/api/v1/media/downloads/x?sig=1',
    expires_at: '2026-10-28T12:00:00Z',
    file_name: fileName,
    tagged,
    notice: tagged ? null : 'tagger_unavailable',
  });

afterEach(() => {
  document.body.innerHTML = '';
});

describe('downloads', () => {
  it('downloads a track from its menu with the tags of its context', async () => {
    const saved: string[][] = [];
    setPlatform({
      ...webPlatform,
      saveUrl: (url, name) => (saved.push([url, name]), Promise.resolve('saved')),
    });
    const { server } = fakeServices({
      'POST /api/v1/library/tracks/t1/download': () => answer(true, '02 Treibeis.flac'),
    });
    const wrapper = await mountWithApp(PlayableTrackRow, {
      props: { track, context: 'release' },
    });

    await wrapper.find('[data-testid="more-t1"]').trigger('click');
    await vi.waitFor(() =>
      expect(document.body.querySelector('[data-testid="download-t1"]')).not.toBeNull(),
    );
    document.body.querySelector<HTMLElement>('[data-testid="download-t1"]')!.click();
    await vi.waitFor(() => expect(saved).toHaveLength(1));

    expect(server.calls).toContain('POST /api/v1/library/tracks/t1/download');
    expect(saved[0]).toEqual(['/api/v1/media/downloads/x?sig=1', '02 Treibeis.flac']);
    expect(useDownloadStore().notice).toBeNull();
  });

  it('says when an album comes without context tags, until dismissed', async () => {
    const saved: string[][] = [];
    setPlatform({
      ...webPlatform,
      saveUrl: (url, name) => (saved.push([url, name]), Promise.resolve('saved')),
    });
    fakeServices({
      'POST /api/v1/library/releases/r1/download': () =>
        answer(false, 'Nordlicht - Polarnacht.zip'),
    });
    const wrapper = await mountWithApp(DownloadNotice);

    await useDownloadStore().downloadRelease('r1');
    await flushPromises();

    expect(saved[0]![1]).toBe('Nordlicht - Polarnacht.zip');
    expect(wrapper.find('[data-testid="download-notice"]').text()).toContain(
      'Ohne Kontext-Tags geladen',
    );
    await wrapper.find('[data-testid="download-notice-close"]').trigger('click');
    expect(wrapper.find('[data-testid="download-notice"]').exists()).toBe(false);
  });

  it('reports a download that could not start', async () => {
    const saved: string[][] = [];
    setPlatform({
      ...webPlatform,
      saveUrl: (url, name) => (saved.push([url, name]), Promise.resolve('saved')),
    });
    fakeServices({
      'POST /api/v1/library/tracks/t1/download': () => json({ detail: 'unknown_track' }, 404),
    });
    const wrapper = await mountWithApp(DownloadNotice);

    await useDownloadStore().downloadTrack('t1');
    await flushPromises();

    expect(saved).toEqual([]);
    expect(wrapper.find('[data-testid="download-notice"]').text()).toContain(
      'konnte nicht gestartet werden',
    );
  });
});

describe('saving files in the desktop app', () => {
  const PATH = '/api/v1/media/downloads/x?sig=1';

  async function app(save: SaveOutcome, tagged = true) {
    const native = fakeNative({
      server: { url: 'https://music.example.org', deviceId: null, insecureConfirmed: false },
    });
    native.save = save;
    bridge.native = native;
    vi.stubEnv('DEV', false);
    setPlatform(await desktopPlatform());
    vi.unstubAllEnvs();
    fakeServices({
      'POST /api/v1/library/releases/r1/download': () => answer(tagged, 'Polarnacht.zip'),
    });
    const wrapper = await mountWithApp(DownloadNotice);
    const downloads = useDownloadStore();
    const notice = () => wrapper.find('[data-testid="download-notice"]');
    return { native, wrapper, downloads, notice };
  }

  it('hands the path of the server to the app, never an address', async () => {
    const { native, downloads } = await app({ saved: true });

    await downloads.downloadRelease('r1');

    expect(native.commands('save_url')[0]!.args).toEqual({
      id: expect.any(String),
      path: PATH,
      name: 'Polarnacht.zip',
    });
  });

  it('shows the progress under the chosen name, then that the file is saved', async () => {
    let release!: () => void;
    const { native, wrapper, downloads, notice } = await app({
      saved: true,
      chosenName: 'Winter.zip',
      progress: [{ received: 25, total: 100 }],
    });
    const original = native.invoke;
    native.invoke = (command, args, options) => {
      const done = original(command, args, options);
      return command === 'save_url'
        ? new Promise<void>((resolve) => (release = resolve)).then(() => done)
        : done;
    };

    const saving = downloads.downloadRelease('r1');
    await vi.waitFor(() => expect(release).toBeDefined());
    await flushPromises();

    const progress = wrapper.find('[data-testid="download-progress"]');
    expect(progress.text()).toContain('Winter.zip wird gespeichert');
    expect(progress.text()).toContain('25 %');
    expect(downloads.busy).toBe(false);

    release();
    await saving;
    await flushPromises();
    expect(wrapper.find('[data-testid="download-progress"]').exists()).toBe(false);
    expect(notice().text()).toContain('Die Datei wurde gespeichert.');
    expect(native.listeners.size).toBe(0);
  });

  it('keeps the progress of two downloads at once apart', async () => {
    const { native, wrapper, downloads } = await app({ saved: true });
    const running = new Map<string, () => void>();
    const original = native.invoke;
    native.invoke = (command, args, options) => {
      if (command !== 'save_url') return original(command, args, options);
      const { id } = args as { id: string };
      return new Promise((resolve) => running.set(id, () => resolve({ saved: true })));
    };
    const progress = (id: string, name: string, received: number) => {
      for (const listener of native.listeners) {
        listener({ payload: { id, name, received, total: 100 } });
      }
    };
    const shown = () =>
      wrapper.findAll('[data-testid="download-progress"]').map((entry) => entry.text());

    const first = downloads.downloadRelease('r1');
    const second = downloads.downloadRelease('r1');
    await vi.waitFor(() => expect(running.size).toBe(2));
    const [one, two] = [...running.keys()] as [string, string];
    // The later one reports first.
    progress(two, 'Zwei.zip', 60);
    progress(one, 'Eins.zip', 10);
    await flushPromises();

    expect(shown()).toHaveLength(2);
    expect(shown().find((text) => text.includes('Zwei.zip'))).toContain('60 %');
    expect(shown().find((text) => text.includes('Eins.zip'))).toContain('10 %');

    running.get(one)!();
    await first;
    await flushPromises();
    expect(shown()).toHaveLength(1);
    expect(shown()[0]).toContain('Zwei.zip');
    running.get(two)!();
    await second;
  });

  it('says both that the file is saved and that it has no context tags', async () => {
    const { downloads, notice } = await app({ saved: true }, false);

    await downloads.downloadRelease('r1');
    await flushPromises();

    expect(notice().text()).toContain('Gespeichert, aber ohne Kontext-Tags');
  });

  // @scenario client-apps > Saving files > Dialog cancelled
  it.each([true, false])('reports nothing after a cancelled dialog', async (tagged) => {
    const { native, wrapper, downloads, notice } = await app({ saved: false }, tagged);
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, 'click');

    await downloads.downloadRelease('r1');
    await flushPromises();

    expect(notice().exists()).toBe(false);
    expect(wrapper.find('[data-testid="download-progress"]').exists()).toBe(false);
    expect(clicked).not.toHaveBeenCalled();
    expect(native.commands('save_bytes')).toHaveLength(0);
    clicked.mockRestore();
  });

  it('reports a file that could not be saved', async () => {
    const { wrapper, downloads, notice } = await app({
      code: 'connection_lost',
      progress: [{ received: 25, total: null }],
    });

    await downloads.downloadRelease('r1');
    await flushPromises();

    expect(notice().text()).toContain('Die Datei konnte nicht gespeichert werden.');
    expect(wrapper.find('[data-testid="download-progress"]').exists()).toBe(false);
  });

  it('saves a playlist through the same dialog', async () => {
    const { native, downloads, notice } = await app({ saved: true });

    await downloads.saveBlob(new Blob(['#EXTM3U\n']), 'Winter Abend.m3u8');
    await flushPromises();

    const [call] = native.commands('save_bytes');
    expect(new TextDecoder().decode(call!.args as Uint8Array)).toBe('#EXTM3U\n');
    expect(call!.options).toEqual({ headers: { 'x-file-name': 'Winter%20Abend.m3u8' } });
    expect(notice().text()).toContain('Die Datei wurde gespeichert.');
  });
});

describe('links', () => {
  it('asks for a new window, which the app never opens itself', async () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    vi.stubEnv('DEV', false);
    bridge.native = fakeNative();
    const desktop = await desktopPlatform();
    vi.unstubAllEnvs();

    desktop.openExternal('https://publisher.example/work/1');

    expect(open).toHaveBeenCalledWith('https://publisher.example/work/1', '_blank', 'noopener');
    vi.unstubAllGlobals();
  });
});
