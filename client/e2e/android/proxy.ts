/**
 * Between the app and the server: it notes what the player asks, and can let the server answer
 * and lose the answer on the way, as a phone's network does.
 */
import { createServer, request, type Server as HttpServer } from 'node:http';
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

  /** Lose the first answer to each distinct request of the player. */
  losing = false;
  private readonly lost = new Set<string>();
  private readonly sockets = new Set<Socket>();
  private server: HttpServer | undefined;

  constructor(private readonly target: number) {}

  listen(port: number): Promise<void> {
    const server = createServer((incoming, outgoing) => {
      if (Date.now() < this.dead) {
        incoming.socket.destroy();
        return;
      }
      const progress = incoming.url === '/api/v1/playback/progress' && incoming.method === 'POST';
      if (incoming.url === '/api/v1/playback/skip') this.skips += 1;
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
          outgoing.writeHead(answer.statusCode ?? 502, answer.headers);
          if (this.cutDownload && incoming.url?.includes('/media/downloads/')) {
            this.cutDownload = false;
            answer.once('data', (first: Buffer) => {
              outgoing.write(first, () => incoming.socket.destroy());
              answer.destroy();
            });
            return;
          }
          answer.pipe(outgoing);
        },
      );
      upstream.on('error', () => outgoing.destroy());
      outgoing.on('close', () => upstream.destroy());
      if (progress) incoming.on('data', (chunk: Buffer) => body.push(chunk));
      incoming.pipe(upstream);
    });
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
    this.server = server;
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
    this.server?.close();
  }
}
