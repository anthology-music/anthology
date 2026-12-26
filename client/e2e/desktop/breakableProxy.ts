/**
 * In front of the server of the WebDriver test: a connection that can break off. It forwards
 * requests and WebSockets, notes the downloads of audio originals, and can stop one of them
 * halfway.
 */
import { createServer, request, type ServerResponse } from 'node:http';
import { connect, type Socket } from 'node:net';

export interface Download {
  path: string;
  range: string | undefined;
  ifRange: string | undefined;
  status: number;
}

const ORIGINALS = '/api/v1/media/originals/';

export async function breakableProxy(port: number, upstream: number) {
  const sockets = new Set<Socket>();
  const downloads: Download[] = [];
  let down = false;
  let halfway: (() => void) | null = null;

  const server = createServer((incoming, outgoing) => {
    const { method, url = '/', headers } = incoming;
    const forwarded = request({ host: '127.0.0.1', port: upstream, method, path: url, headers });
    forwarded.on('response', (answer) => {
      const status = answer.statusCode ?? 502;
      const path = url.split('?')[0]!;
      const original = method === 'GET' && path.startsWith(ORIGINALS);
      if (original) {
        const { range, 'if-range': ifRange } = headers;
        downloads.push({ path, range, ifRange: ifRange?.toString(), status });
      }
      outgoing.writeHead(status, answer.headers);
      const held = original ? halfway : null;
      if (held) {
        halfway = null;
        sendHalf(answer, outgoing, held);
      } else {
        answer.pipe(outgoing);
      }
    });
    forwarded.on('error', () => outgoing.destroy());
    incoming.pipe(forwarded);
  });

  server.on('connection', (socket) => {
    if (down) {
      socket.destroy();
      return;
    }
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
  });

  // The sync WebSocket.
  server.on('upgrade', (incoming, socket: Socket, head) => {
    const forwarded = connect(upstream, '127.0.0.1', () => {
      const lines = [`${incoming.method} ${incoming.url} HTTP/1.1`];
      for (let at = 0; at < incoming.rawHeaders.length; at += 2) {
        lines.push(`${incoming.rawHeaders[at]}: ${incoming.rawHeaders[at + 1]}`);
      }
      forwarded.write(`${lines.join('\r\n')}\r\n\r\n`);
      forwarded.write(head);
      forwarded.pipe(socket);
      socket.pipe(forwarded);
    });
    forwarded.on('error', () => socket.destroy());
    socket.on('error', () => forwarded.destroy());
    socket.on('close', () => forwarded.destroy());
    forwarded.on('close', () => socket.destroy());
  });

  await new Promise<void>((resolve) => server.listen(port, '0.0.0.0', resolve));

  const drop = () => {
    for (const socket of sockets) socket.destroy();
  };
  return {
    downloads,
    /** The next download of an original stops after half of it; `then` is told once. */
    stopHalfway(then: () => void): void {
      halfway = then;
    },
    /** Every connection ends and no new one is taken, until `mend`. */
    breakOff(): void {
      down = true;
      drop();
    },
    mend(): void {
      down = false;
    },
    drop,
    async close(): Promise<void> {
      drop();
      await new Promise((resolve) => server.close(resolve));
    },
  };
}

/** The headers and the first half of the body; the rest never comes. */
function sendHalf(answer: NodeJS.ReadableStream, outgoing: ServerResponse, then: () => void): void {
  const chunks: Buffer[] = [];
  answer.on('data', (chunk: Buffer) => chunks.push(chunk));
  answer.on('end', () => {
    const body = Buffer.concat(chunks);
    outgoing.write(body.subarray(0, Math.floor(body.length / 2)), then);
  });
}
