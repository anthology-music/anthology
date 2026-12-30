/** What of a served fragmented MP4 matters for seeking: its fragment index. */

interface Box {
  type: string;
  at: number;
  body: number;
  end: number;
}

function boxes(file: Buffer, from: number, to: number): Box[] {
  const found: Box[] = [];
  for (let at = from; at + 8 <= to;) {
    const size = file.readUInt32BE(at);
    if (size < 8) break;
    found.push({ type: file.toString('latin1', at + 4, at + 8), at, body: at + 8, end: at + size });
    at += size;
  }
  return found;
}

export function examine(file: Buffer) {
  const top = boxes(file, 0, file.length);
  const fragments = top.filter((box) => box.type === 'moof').map((box) => box.at);
  const indexed: number[] = [];
  const mfra = top.find((box) => box.type === 'mfra');
  for (const tfra of mfra ? boxes(file, mfra.body, mfra.end) : []) {
    if (tfra.type !== 'tfra') continue;
    const version = file.readUInt8(tfra.body);
    const sizes = file.readUInt32BE(tfra.body + 8);
    const numbers = ((sizes >> 4) & 3) + ((sizes >> 2) & 3) + (sizes & 3) + 3;
    let at = tfra.body + 16;
    for (let left = file.readUInt32BE(tfra.body + 12); left > 0; left -= 1) {
      at += version === 1 ? 8 : 4;
      indexed.push(version === 1 ? Number(file.readBigUInt64BE(at)) : file.readUInt32BE(at));
      at += (version === 1 ? 8 : 4) + numbers;
    }
  }
  const shifts = indexed.map((offset) => {
    const nearest = fragments.reduce((a, b) =>
      Math.abs(b - offset) < Math.abs(a - offset) ? b : a,
    );
    return nearest - offset;
  });
  return {
    bytes: file.length,
    fragments: fragments.length,
    indexed: indexed.length,
    /** How far the index points beside the fragments it means; all zero if it is right. */
    shifts: [...new Set(shifts)],
  };
}
