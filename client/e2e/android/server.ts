/**
 * The real server and tagger on SQLite with generated media, in the container of
 * tools/android-check. The emulator reaches them at 10.0.2.2.
 */
import { type ChildProcess, execFileSync, spawn } from 'node:child_process';
import {
  chmodSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

import { until } from './device';
import { Proxy } from './proxy';

const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
/** What the app is given; the server itself listens behind the proxy. */
const PORT = 8490;
const SERVER_PORT = 8491;
const TAGGER_PORT = 8410;
const RAUMFELD_PORT = 8431;
export const ADMIN = { name: 'Lukas', username: 'lukas', password: 'correct horse battery' };
/** As the emulator reaches this machine. */
export const APP_ADDRESS = `10.0.2.2:${PORT}`;
const TLS_PORT = 8493;
/** The same server over HTTPS, with a certificate of an authority of its own. */
export const APP_TLS_ADDRESS = `10.0.2.2:${TLS_PORT}`;
const loopback = `http://127.0.0.1:${SERVER_PORT}`;

export interface Track {
  title: string;
  album: string;
  format: 'flac' | 'mp3' | 'm4a';
  seconds: number;
  /** Noise does not compress: the file is larger than what the player buffers. */
  noise?: boolean;
}

export const TRACKS: Track[] = [
  // Twelve short tracks: a queue keeps a track only once.
  ...(['flac', 'mp3', 'm4a'] as const).flatMap((format, first) =>
    [1, 4, 7, 10].map((start) => ({
      title: `Queue ${start + first}`,
      album: `Queue ${format}`,
      format,
      seconds: 25,
    })),
  ),
  { title: 'Long FLAC', album: 'Long flac', format: 'flac', seconds: 120 },
  { title: 'Long MP3', album: 'Long mp3', format: 'mp3', seconds: 120 },
  { title: 'Long M4A', album: 'Long m4a', format: 'm4a', seconds: 120 },
  { title: 'Transcoded', album: 'Transcoded', format: 'flac', seconds: 120 },
  { title: 'Growing', album: 'Growing', format: 'flac', seconds: 180 },
  { title: 'Noise 1', album: 'Noise', format: 'flac', seconds: 420, noise: true },
  { title: 'Noise 2', album: 'Noise', format: 'flac', seconds: 25, noise: true },
  // Their files or rows are destroyed by a case.
  { title: 'Broken', album: 'Broken', format: 'flac', seconds: 25 },
  // Long enough to be removed while it still plays.
  { title: 'Doomed', album: 'Doomed', format: 'flac', seconds: 90 },
  { title: 'Withdrawn', album: 'Withdrawn', format: 'flac', seconds: 25 },
];

/** How long signed addresses and access tokens live: several times within a queue. */
const LIFETIME_SECONDS = 60;

/** Changes that nobody else can make to a device's queue, by the server's own code. */
const CHANGE = `
import asyncio, sys, uuid
from sqlalchemy import delete
import anthology.models
from anthology.core.changes import ChangeOperation, ChangeScope, record_change
from anthology.core.config import Settings
from anthology.db import create_engine, create_sessionmaker
from anthology.library.models import Track
from anthology.playback import service
from anthology.playback.models import PlayQueue, PlayQueueEntry

async def main(what, key):
    engine = create_engine(Settings())
    async with create_sessionmaker(engine)() as session, session.begin():
        if what == "entry":
            entry = await session.get(PlayQueueEntry, int(key))
            await service.remove(session, await session.get(PlayQueue, entry.queue_id), entry.id)
        else:
            track = uuid.UUID(key)
            await session.execute(delete(Track).where(Track.id == track))
            # The change entry makes playback take the track's entries out of the queues.
            await record_change(session, entity_type="track", entity_id=track,
                                operation=ChangeOperation.DELETE, scope=ChangeScope.SHARED)
    await engine.dispose()

asyncio.run(main(*sys.argv[1:]))
`;

const CODEC = {
  flac: ['-c:a', 'flac'],
  mp3: ['-c:a', 'libmp3lame', '-b:a', '192k'],
  m4a: ['-c:a', 'aac', '-b:a', '192k'],
};

function generate(folder: string): void {
  for (const [index, track] of TRACKS.entries()) {
    const album = join(folder, track.album);
    mkdirSync(album, { recursive: true });
    const source = track.noise
      ? `anoisesrc=amplitude=0.1:seed=${index}:sample_rate=44100:duration=${track.seconds}`
      : `sine=frequency=${220 + index * 30}:sample_rate=44100:duration=${track.seconds}`;
    execFileSync('ffmpeg', [
      '-hide_banner',
      '-loglevel',
      'error',
      '-f',
      'lavfi',
      '-i',
      source,
      '-ac',
      '2',
      ...CODEC[track.format],
      '-metadata',
      `title=${track.title}`,
      '-metadata',
      'artist=Proof',
      '-metadata',
      `album=${track.album}`,
      '-metadata',
      `track=${index + 1}`,
      join(album, `${String(index + 1).padStart(2, '0')}.${track.format}`),
    ]);
  }
}

/** SQLite keeps IDs without dashes. */
const uuid = (id: string) => id.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5');

/** Its own process group, so that stopping it also stops what `uv run` started. */
function start(args: string[], cwd: string, env: NodeJS.ProcessEnv): ChildProcess {
  return spawn('uv', ['run', '--frozen', '--no-sync', ...args], {
    cwd,
    env,
    stdio: ['ignore', 'inherit', 'inherit'],
    detached: true,
  });
}

async function stop(child: ChildProcess | undefined): Promise<void> {
  if (!child?.pid) return;
  try {
    process.kill(-child.pid, 'SIGTERM');
  } catch {
    return;
  }
  await sleep(1_000);
  try {
    process.kill(-child.pid, 'SIGKILL');
  } catch {
    // Gone already.
  }
}

export class Server {
  readonly folder = mkdtempSync(join(tmpdir(), 'anthology-android-e2e-'));
  /** While this file exists, FFmpeg reads at six times real time: a transcode takes a while. */
  readonly slow = join(this.folder, 'slow-transcodes');
  private readonly data = join(this.folder, 'server');
  private server: ChildProcess | undefined;
  private venvs = '';
  private ffmpeg = '';
  private tls: Promise<{ certificate: string; storeName: string }> | undefined;
  /** The version the server is a release of; null: it is none, as usual. */
  released: string | null = null;
  private tagger: ChildProcess | undefined;
  private speakers: ChildProcess | undefined;
  private token = '';
  private env: NodeJS.ProcessEnv = {};
  readonly proxy = new Proxy(SERVER_PORT);

  async start(): Promise<void> {
    mkdirSync(join(this.data, 'cache'), { recursive: true });
    generate(join(this.folder, 'imports'));
    const ffmpeg = join(this.folder, 'ffmpeg');
    writeFileSync(
      ffmpeg,
      `#!/bin/sh
if [ -e "${this.slow}" ]; then
  case "$*" in *frag_keyframe*) exec ffmpeg -readrate 6 "$@" ;; esac
fi
exec ffmpeg "$@"
`,
    );
    chmodSync(ffmpeg, 0o755);
    const venvs = process.env.ANTHOLOGY_E2E_VENVS ?? join(ROOT, '.cache/android');
    this.venvs = venvs;
    this.ffmpeg = ffmpeg;
    this.env = this.environment(venvs, ffmpeg);
    execFileSync('uv', ['run', '--frozen', '--no-sync', 'alembic', 'upgrade', 'head'], {
      cwd: join(ROOT, 'server'),
      env: this.environment(venvs, ffmpeg),
      stdio: 'inherit',
    });
    this.tagger = start(
      [
        'uvicorn',
        'tagger.app:create_app',
        '--factory',
        '--port',
        String(TAGGER_PORT),
        '--log-level',
        'warning',
      ],
      join(ROOT, 'services/tagger'),
      {
        ...process.env,
        UV_PROJECT_ENVIRONMENT: join(venvs, 'tagger-venv'),
        ANTHOLOGY_TAGGER_ROOTS: ['library', 'cache', 'imports']
          .map((d) => join(this.data, d))
          .join(),
        ANTHOLOGY_TAGGER_CACHE_ROOT: join(this.data, 'cache'),
        ANTHOLOGY_TAGGER_JOURNAL_DIR: join(this.data, 'cache', 'tag-journal'),
      },
    );
    // A Raumfeld host with one zone, without any speaker (tools/fake-raumfeld).
    this.speakers = start(
      [
        'anthology-fake-raumfeld',
        '--port',
        String(RAUMFELD_PORT),
        '--setup',
        join(ROOT, 'client/e2e/raumfeld.json'),
      ],
      join(ROOT, 'server'),
      this.environment(venvs, ffmpeg),
    );
    await this.startServer();
    await this.seed();
    await this.proxy.listen(PORT);
  }

  private async startServer(release?: { version: string; publicKey: string }): Promise<void> {
    const factory = release
      ? ['proof_release:create_app', '--app-dir', join(ROOT, 'tools/android-check')]
      : ['anthology.api.app:create_app'];
    this.server = start(
      // With the access log: it shows which ranges the player asks for.
      ['uvicorn', ...factory, '--factory', '--host', '127.0.0.1', '--port', String(SERVER_PORT)],
      join(ROOT, 'server'),
      {
        ...this.environment(this.venvs, this.ffmpeg),
        ...(release && {
          ANTHOLOGY_BUILD_VERSION: `v${release.version}`,
          // Never ask GitHub: the packages lie in the operator's folder.
          ANTHOLOGY_APPS_DOWNLOAD: 'false',
          ANTHOLOGY_PROOF_PUBLIC_KEY: release.publicKey,
        }),
      },
    );
    await until(
      'the server is ready',
      async () => ((await fetch(`${loopback}/api/v1/ready`)).ok ? true : undefined),
      120_000,
    );
  }

  /** Put `apk` into the operator's folder as the package of the release `version`. */
  private publish(version: string, apk: string): string {
    return execFileSync(
      'uv',
      [
        'run',
        '--frozen',
        '--no-sync',
        'python',
        join(ROOT, 'tools/android-check/proof_release.py'),
        'publish',
        join(this.data, 'apps'),
        version,
        apk,
        join(this.folder, 'release-key'),
      ],
      { cwd: join(ROOT, 'server'), env: this.env, encoding: 'utf8' },
    ).trim();
  }

  /**
   * Restart the server as the release `version` that offers `apk`; without arguments as the
   * server of the other cases again, which is no release.
   */
  async release(version?: string, apk?: string): Promise<void> {
    const publicKey = version ? this.publish(version, apk!) : '';
    await stop(this.server);
    await this.startServer(version ? { version, publicKey } : undefined);
    this.released = version ?? null;
  }

  private environment(venvs: string, ffmpeg: string): NodeJS.ProcessEnv {
    return {
      ...process.env,
      UV_PROJECT_ENVIRONMENT: join(venvs, 'server-venv'),
      ANTHOLOGY_DATA_DIR: this.data,
      ANTHOLOGY_IMPORT_ROOTS: join(this.folder, 'imports'),
      ANTHOLOGY_TAGGER_URL: `http://127.0.0.1:${TAGGER_PORT}`,
      ANTHOLOGY_FFMPEG_PATH: ffmpeg,
      ANTHOLOGY_LOG_LEVEL: 'WARNING',
      ANTHOLOGY_MEDIA_URL_CLIENT_TTL_SECONDS: String(LIFETIME_SECONDS),
      ANTHOLOGY_ACCESS_TOKEN_TTL_SECONDS: String(LIFETIME_SECONDS),
      // Never reach the real MusicBrainz or search the network for speakers.
      ANTHOLOGY_MUSICBRAINZ_PUBLIC_URL: 'http://127.0.0.1:9',
      ANTHOLOGY_OUTPUT_DISCOVERY: 'false',
      ANTHOLOGY_RAUMFELD_HOSTS: `127.0.0.1:${RAUMFELD_PORT}`,
      ANTHOLOGY_OUTPUT_MEDIA_URL: loopback,
    };
  }

  /**
   * Serve HTTPS too, with an authority and a certificate made now, and return the authority's
   * certificate and the name Android's store of authorities wants for it.
   */
  serveTls(): Promise<{ certificate: string; storeName: string }> {
    return (this.tls ??= this.startTls());
  }

  private async startTls(): Promise<{ certificate: string; storeName: string }> {
    const file = (name: string) => join(this.folder, name);
    const openssl = (...args: string[]) => execFileSync('openssl', args, { encoding: 'utf8' });
    const key = ['-newkey', 'rsa:2048', '-nodes'];
    openssl(
      ...['req', '-x509', ...key, '-days', '2', '-subj', '/CN=Anthology proof authority'],
      ...['-keyout', file('authority.key'), '-out', file('authority.pem')],
    );
    openssl(
      ...['req', ...key, '-subj', '/CN=10.0.2.2'],
      ...['-keyout', file('server.key'), '-out', file('server.csr')],
    );
    writeFileSync(
      file('server.ext'),
      'subjectAltName=IP:10.0.2.2\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n',
    );
    openssl(
      ...['x509', '-req', '-in', file('server.csr'), '-days', '2', '-extfile', file('server.ext')],
      ...['-CA', file('authority.pem'), '-CAkey', file('authority.key'), '-CAcreateserial'],
      ...['-out', file('server.pem')],
    );
    await this.proxy.listen(TLS_PORT, {
      key: readFileSync(file('server.key')),
      cert: readFileSync(file('server.pem')),
    });
    const hash = openssl('x509', '-in', file('authority.pem'), '-noout', '-subject_hash_old');
    return { certificate: file('authority.pem'), storeName: `${hash.trim()}.0` };
  }

  async stop(): Promise<void> {
    this.proxy.close();
    await stop(this.server);
    await stop(this.tagger);
    await stop(this.speakers);
    rmSync(this.folder, { recursive: true, force: true });
  }

  private async api<T>(path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = this.token
      ? { Authorization: `Bearer ${this.token}` }
      : {};
    const request: RequestInit = { headers };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      request.method = 'POST';
      request.body = JSON.stringify(body);
    }
    const response = await fetch(`${loopback}/api/v1${path}`, request);
    if (!response.ok) throw new Error(`${path}: ${response.status}`);
    return (await response.json()) as T;
  }

  private async seed(): Promise<void> {
    const { access_token } = await this.api<{ access_token: string }>('/setup', {
      username: ADMIN.username,
      display_name: ADMIN.name,
      password: ADMIN.password,
      device: { name: 'Seed', type: 'web', platform: 'test' },
    });
    this.token = access_token;
    const { folders } = await this.api<{ folders: { path: string }[] }>('/library-import/folders');
    const { import_id: id } = await this.api<{ import_id: string }>('/library-imports', {
      path: folders[0]!.path,
    });
    // Confirmation is refused while the folder is still being scanned.
    await until(
      'the scan is reported',
      async () => {
        await this.api(`/library-imports/${id}/confirm`, {});
        return true;
      },
      120_000,
    );
    await until(
      'all tracks are imported',
      () => (Object.keys(this.tracks()).length === TRACKS.length ? true : undefined),
      120_000,
    );
    await this.covers();
  }

  /** A generated cover for the albums of the queue, for the lock screen. */
  private async covers(): Promise<void> {
    const file = join(this.folder, 'cover.png');
    execFileSync('ffmpeg', [
      '-hide_banner',
      '-loglevel',
      'error',
      '-f',
      'lavfi',
      '-i',
      'testsrc=size=600x600',
      '-frames:v',
      '1',
      file,
    ]);
    const releases = this.query<{ id: string }>(
      "select id from releases where title like 'Queue %'",
    );
    for (const { id } of releases) {
      const answer = await fetch(`${loopback}/api/v1/releases/${uuid(id)}/cover`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${this.token}`, 'Content-Type': 'image/png' },
        body: readFileSync(file),
      });
      if (!answer.ok) throw new Error(`cover: ${answer.status}`);
    }
  }

  private change(what: 'entry' | 'track', key: string): void {
    execFileSync('uv', ['run', '--frozen', '--no-sync', 'python', '-c', CHANGE, what, key], {
      cwd: join(ROOT, 'server'),
      env: this.env,
      stdio: 'inherit',
    });
  }

  /** Remove the entry of this title from the queue of the device that plays. */
  removeEntry(title: string): void {
    const found = this.query<{ id: number }>(
      `select e.id as id from play_queue_entries e
         join tracks t on t.id = e.track_id
         join recordings r on r.id = t.recording_id
         where r.title = '${title}' order by e.id desc limit 1`,
    )[0];
    if (!found) throw new Error(`not in the queue: ${title}`);
    this.change('entry', String(found.id));
  }

  /** The release of the track of this title. */
  releaseOf(title: string): string {
    const found = this.query<{ id: string }>(
      `select t.release_id as id from tracks t join recordings r on r.id = t.recording_id
         where r.title = '${title}'`,
    )[0]!;
    return uuid(found.id);
  }

  /** Remove a track from the library. */
  removeTrack(title: string): void {
    this.change('track', this.tracks()[title]!);
  }

  /** The original is gone from the disk: the entry cannot be delivered. */
  removeFile(title: string): void {
    const found = this.query<{ path: string }>(
      `select a.path as path from audio_files a
         join recordings r on r.id = a.recording_id where r.title = '${title}'`,
    )[0]!;
    const path = found.path.startsWith('/') ? found.path : join(this.data, 'library', found.path);
    rmSync(path);
  }

  /** A playlist of these tracks; its ID. */
  async playlist(titles: string[]): Promise<string> {
    // The token of the seed has long expired.
    this.token = '';
    const { access_token } = await this.api<{ access_token: string }>('/auth/login', {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'Lists', type: 'web', platform: 'test' },
    });
    this.token = access_token;
    const { id } = await this.api<{ id: string }>('/playlists', { name: 'Proof' });
    const ids = this.tracks();
    await this.api(`/playlists/${id}/entries`, { ids: titles.map((title) => ids[title]) });
    return id;
  }

  /** The counted plays with their times, in their order. */
  history(): { title: string; playedAt: number }[] {
    return this.query<{ title: string; at: string }>(
      `select r.title as title, h.played_at as at from play_history h
         join recordings r on r.id = h.recording_id order by h.id`,
    ).map(({ title, at }) => ({ title, playedAt: Date.parse(`${at.replace(' ', 'T')}Z`) }));
  }

  /** The titles of the queue of the device that plays, in their order. */
  queueTitles(): string[] {
    return this.query<{ title: string }>(
      `select r.title as title from play_queue_entries e
         join tracks t on t.id = e.track_id
         join recordings r on r.id = t.recording_id
         where e.queue_id = (select id from play_queues where output_zone_id is null
                              order by updated_at desc limit 1)
         order by e.position, e.id`,
    ).map((row) => row.title);
  }

  /** How many albums and playlists are marked for offline use. */
  markCount(): number {
    return this.query<{ count: number }>('select count(*) as count from offline_marks')[0]!.count;
  }

  /** Sign the app's device out, from another device of the same user. */
  async signAppOut(): Promise<void> {
    const { access_token } = await this.api<{ access_token: string }>('/auth/login', {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'Other', type: 'web', platform: 'test' },
    });
    const headers = { Authorization: `Bearer ${access_token}` };
    const listed = await fetch(`${loopback}/api/v1/me/devices`, { headers });
    const devices = (await listed.json()) as {
      items: { device_id: string; platform: string }[];
    };
    const apps = devices.items.filter((device) =>
      device.platform.toLowerCase().includes('android'),
    );
    if (!apps.length) throw new Error(`no app device in ${JSON.stringify(devices)}`);
    for (const device of apps) {
      const answer = await fetch(`${loopback}/api/v1/me/devices/${device.device_id}`, {
        method: 'DELETE',
        headers,
      });
      if (!answer.ok) throw new Error(`sign out: ${answer.status}`);
    }
  }

  /** What the web client's "Connect app" gets: a single-use code for this user. */
  async signInCode(): Promise<string> {
    const { access_token } = await this.api<{ access_token: string }>('/auth/login', {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'Browser', type: 'web', platform: 'test' },
    });
    const answer = await fetch(`${loopback}/api/v1/auth/codes`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${access_token}` },
    });
    if (!answer.ok) throw new Error(`code: ${answer.status}`);
    return ((await answer.json()) as { code: string }).code;
  }

  slowDown(on: boolean): void {
    if (on) writeFileSync(this.slow, '');
    else rmSync(this.slow, { force: true });
  }

  /** The sizes of the files of the transcode cache: each transcode and its tagged copies. */
  transcodes(): number[] {
    const folder = join(this.data, 'cache', 'transcodes');
    return readdirSync(folder, { recursive: true, encoding: 'utf8' })
      .filter((name) => name.endsWith('.m4a'))
      .map((name) => statSync(join(folder, name)).size);
  }

  private query<T>(sql: string): T[] {
    const database = new DatabaseSync(join(this.data, 'anthology.db'), { readOnly: true });
    try {
      return database.prepare(sql).all() as T[];
    } finally {
      database.close();
    }
  }

  /** Track IDs by title. */
  tracks(): Record<string, string> {
    const rows = this.query<{ id: string; title: string }>(
      'select t.id as id, r.title as title from tracks t join recordings r on r.id = t.recording_id',
    );
    return Object.fromEntries(rows.map(({ id, title }) => [title, uuid(id)]));
  }

  /** Whether the queue of a speaker zone says it plays; undefined without such a queue. */
  zonePlaying(): boolean | undefined {
    const found = this.query<{ playing: number }>(
      'select playing from play_queues where output_zone_id is not null',
    )[0];
    return found && Boolean(found.playing);
  }

  /** The titles of the plays that the server counted, in their order. */
  plays(): string[] {
    return this.query<{ title: string }>(
      `select r.title as title from play_history h
         join recordings r on r.id = h.recording_id order by h.id`,
    ).map((row) => row.title);
  }

  /** Whether the queue of the device that plays says it plays. */
  playing(): boolean {
    const found = this.query<{ playing: number }>(
      'select playing from play_queues order by updated_at desc',
    )[0];
    return Boolean(found?.playing);
  }

  /** The position that the queue of the device that plays has. */
  positionMs(): number {
    return this.query<{ position: number }>(
      'select position_ms as position from play_queues order by updated_at desc',
    )[0]!.position;
  }

  /** The title of the current entry of the queue of the device that plays. */
  queueAt(): string | undefined {
    return this.query<{ title: string }>(
      `select r.title as title from play_queues q
         join play_queue_entries e on e.id = q.current_entry_id
         join tracks t on t.id = e.track_id
         join recordings r on r.id = t.recording_id
         order by q.updated_at desc`,
    )[0]?.title;
  }
}
