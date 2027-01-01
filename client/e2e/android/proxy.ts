/**
 * Between the app and the server: it notes what the player asks, and can let the server answer
 * and lose the answer on the way, as a phone's network does.
 */
import {
  createServer,
  type IncomingMessage,
  request,
  type Server as HttpServer,
  type ServerResponse,
} from 'node:http';
import { createServer as createTlsServer, type ServerOptions } from 'node:https';
import { connect, type Socket } from 'node:net';

export interface Asked {
  at: number;
  body: {
    entry_id: string | null;
    by: number;
    position_ms: number;
    playing: boolean;
    addresses: string[];
  };
  /** The server's answer. */
  status: number;
  /** The answer did not reach the app. */
  lost: boolean;
}

interface Held {
  when: 'before' | 'after';
  reach: () => void;
  released: Promise<void>;
}

export class Proxy {
  /** The requests of the app's player. */
  readonly progress: Asked[] = [];
  /** Skips that the interface sent: for the queue of the app's player there are none. */
  skips = 0;
  /**
   * Lose the network, once, for this long when the app asks for the end of a file, where the
   * index of an M4A is that was not written for streaming.
   */
  outageAtIndex = 0;
  /** How often that happened. */
  outages = 0;
  private dead = 0;
  /** Break the connection off in the middle of the next download. */
  cutDownload = false;
  /** Break off, once, the next file longer than this that the app fetches. */
  cutFileAbove: number | null = null;
  /** The requests for media files (audio and images), with the part that was asked for and when;
   * each is noted once the server has answered. */
  readonly files: { at: number; path: string; range: string | undefined; status: number }[] = [];
  private gate: { reach: () => void; released: Promise<void> } | null = null;

  /** The renewals of the sign-in that reached the server. */
  readonly renewals: { agent: string; status: number }[] = [];
  private held: Held | null = null;
  /** No renewal reaches the server. */
  renewalsLost = false;

  /** Requests of the player that were refused as `invalid_ticket`. */
  refusedTickets = 0;
  /** Since `expireTickets`: the tickets that the interface got anew. */
  private fresh: Set<string> | null = null;

  /** Refuse every ticket of the player until it uses one that the interface gets from now on. */
  expireTickets(): void {
    this.fresh = new Set();
  }

  keepTickets(): void {
    this.fresh = null;
  }

  private refuses(incoming: IncomingMessage): boolean {
    const ticket = incoming.headers['anthology-player-ticket'];
    if (typeof ticket !== 'string' || !this.fresh) return false;
    if (!this.fresh.has(ticket)) return true;
    this.fresh = null;
    return false;
  }

  /** Lose the first answer to each distinct request of the player. */
  losing = false;
  private readonly lost = new Set<string>();
  private readonly sockets = new Set<Socket>();
  private readonly servers: HttpServer[] = [];

  constructor(private readonly target: number) {}

  /**
   * Keep the next renewal of the sign-in: `before` the server hears of it, or `after` the server
   * has replaced the token and before the app gets the answer. On release the first is lost, the
   * second goes on to the app.
   */
  holdRenewal(when: 'before' | 'after'): { reached: Promise<void>; release(): void } {
    let reach!: () => void;
    let release!: () => void;
    const reached = new Promise<void>((resolve) => (reach = resolve));
    const released = new Promise<void>((resolve) => (release = resolve));
    this.held = { when, reach, released };
    return { reached, release };
  }

  /** Keep the answers to requests for audio files until released. */
  holdFiles(): { reached: Promise<void>; release(): void } {
    let reach!: () => void;
    let open!: () => void;
    const reached = new Promise<void>((resolve) => (reach = resolve));
    const released = new Promise<void>((resolve) => (open = resolve));
    this.gate = { reach, released };
    return {
      reached,
      release: () => {
        this.gate = null;
        open();
      },
    };
  }

  /** With `tls`, the same over HTTPS. */
  listen(port: number, tls?: ServerOptions): Promise<void> {
    const handle = (incoming: IncomingMessage, outgoing: ServerResponse) => {
      if (Date.now() < this.dead) {
        incoming.socket.destroy();
        return;
      }
      const at = Date.now();
      const progress = incoming.url === '/api/v1/playback/progress' && incoming.method === 'POST';
      if (incoming.url === '/api/v1/playback/skip') this.skips += 1;
      const renewal = incoming.url === '/api/v1/auth/refresh';
      if (renewal && this.renewalsLost) {
        incoming.socket.destroy();
        return;
      }
      if (this.refuses(incoming)) {
        this.refusedTickets += 1;
        incoming.resume();
        outgoing.writeHead(401, { 'Content-Type': 'application/json' });
        outgoing.end('{"detail":"invalid_ticket"}');
        return;
      }
      const held = renewal ? this.held : null;
      if (held) this.held = null;
      if (held?.when === 'before') {
        held.reach();
        void held.released.then(() => incoming.socket.destroy());
        return;
      }
      const body: Buffer[] = [];
      const upstream = request(
        {
          host: '127.0.0.1',
          port: this.target,
          method: incoming.method,
          path: incoming.url,
          headers: incoming.headers,
        },
        (answer) => {
          if (this.fresh && incoming.url === '/api/v1/playback/player-ticket') {
            const parts: Buffer[] = [];
            answer.on('data', (chunk: Buffer) => parts.push(chunk));
            answer.on('end', () => {
              const { ticket } = JSON.parse(Buffer.concat(parts).toString()) as { ticket: string };
              this.fresh?.add(ticket);
              outgoing.writeHead(answer.statusCode ?? 502, answer.headers);
              outgoing.end(Buffer.concat(parts));
            });
            return;
          }
          if (progress && this.note(Buffer.concat(body), answer.statusCode ?? 0)) {
            answer.resume();
            answer.on('end', () => incoming.socket.destroy());
            return;
          }
          const tail =
            incoming.url?.includes('/media/') &&
            answer.statusCode === 206 &&
            Number(answer.headers['content-length']) < 10_000;
          if (tail && this.outageAtIndex > 0) {
            this.dead = Date.now() + this.outageAtIndex;
            this.outageAtIndex = 0;
            this.outages += 1;
            answer.resume();
            incoming.socket.destroy();
            return;
          }
          const file = incoming.url?.includes('/api/v1/media/') ?? false;
          if (file) {
            this.files.push({
              at,
              path: incoming.url!.split('?')[0]!,
              range: incoming.headers.range,
              status: answer.statusCode ?? 0,
            });
          }
          const deliver = () => {
            outgoing.writeHead(answer.statusCode ?? 502, answer.headers);
            const length = Number(answer.headers['content-length']);
            if (file && this.cutFileAbove !== null && length > this.cutFileAbove) {
              this.cutFileAbove = null;
              let passed = 0;
              answer.on('data', (chunk: Buffer) => {
                passed += chunk.length;
                if (passed < length / 2) return void outgoing.write(chunk);
                // Whatever has left arrives before the connection is gone.
                answer.destroy();
                outgoing.write(chunk, () => incoming.socket.destroy());
              });
              return;
            }
            if (this.cutDownload && incoming.url?.includes('/media/downloads/')) {
              this.cutDownload = false;
              answer.once('data', (first: Buffer) => {
                outgoing.write(first, () => incoming.socket.destroy());
                answer.destroy();
              });
              return;
            }
            answer.pipe(outgoing);
          };
          if (renewal) {
            this.renewals.push({
              agent: incoming.headers['user-agent'] ?? '',
              status: answer.statusCode ?? 0,
            });
          }
          if (file && this.gate) {
            this.gate.reach();
            void this.gate.released.then(deliver);
            return;
          }
          if (!held) return deliver();
          held.reach();
          void held.released.then(deliver);
        },
      );
      upstream.on('error', () => outgoing.destroy());
      outgoing.on('close', () => upstream.destroy());
      if (progress) incoming.on('data', (chunk: Buffer) => body.push(chunk));
      incoming.pipe(upstream);
    };
    const server = tls ? createTlsServer(tls, handle) : createServer(handle);
    // The live connection.
    server.on('upgrade', (incoming, socket: Socket, head) => {
      const upstream = connect(this.target, '127.0.0.1', () => {
        const headers = incoming.rawHeaders.reduce(
          (text, value, i) => text + value + (i % 2 ? '\r\n' : ': '),
          '',
        );
        upstream.write(`${incoming.method} ${incoming.url} HTTP/1.1\r\n${headers}\r\n`);
        upstream.write(head);
        socket.pipe(upstream).pipe(socket);
      });
      upstream.on('error', () => socket.destroy());
      socket.on('error', () => upstream.destroy());
      socket.on('close', () => upstream.destroy());
    });
    server.on('connection', (socket) => {
      this.sockets.add(socket);
      socket.on('close', () => this.sockets.delete(socket));
    });
    this.servers.push(server);
    return new Promise((resolve) => server.listen(port, '0.0.0.0', resolve));
  }

  private note(body: Buffer, status: number): boolean {
    const parsed = JSON.parse(body.toString()) as Asked['body'];
    const key = JSON.stringify([parsed.entry_id, parsed.by, parsed.addresses]);
    const lost = this.losing && !this.lost.has(key);
    if (lost) this.lost.add(key);
    this.progress.push({ at: Date.now(), body: parsed, status, lost });
    return lost;
  }

  close(): void {
    for (const socket of this.sockets) socket.destroy();
    for (const server of this.servers) server.close();
  }
}
