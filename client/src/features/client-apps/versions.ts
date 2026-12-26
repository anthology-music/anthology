/** Comparing app and server (spec: client-apps, Versions of app and server). */

interface Version {
  numbers: number[];
  /** The identifiers of a candidate, e.g. `rc` and `1`; empty for a release. */
  candidate: string[];
}

function read(version: string): Version | null {
  // A build that is no release may spell its version differently: its numbers still count.
  const match = /^(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?/.exec(version);
  if (!match) return null;
  return {
    numbers: [match[1], match[2], match[3] ?? '0'].map(Number),
    candidate: match[4]?.split('.') ?? [],
  };
}

/** The order of semantic versions: a candidate comes before its release. */
function compare(a: Version, b: Version): number {
  for (let index = 0; index < 3; index += 1) {
    const difference = a.numbers[index]! - b.numbers[index]!;
    if (difference) return Math.sign(difference);
  }
  if (!a.candidate.length || !b.candidate.length) {
    return Math.sign(b.candidate.length - a.candidate.length);
  }
  for (let index = 0; index < Math.min(a.candidate.length, b.candidate.length); index += 1) {
    const [left, right] = [a.candidate[index]!, b.candidate[index]!];
    if (left === right) continue;
    const [leftNumber, rightNumber] = [/^\d+$/.test(left), /^\d+$/.test(right)];
    if (leftNumber && rightNumber) return Math.sign(Number(left) - Number(right));
    // Numbers come before words.
    if (leftNumber !== rightNumber) return leftNumber ? -1 : 1;
    return left < right ? -1 : 1;
  }
  return Math.sign(a.candidate.length - b.candidate.length);
}

/**
 * The side the user should update: the app if it is older at all, also by a patch version;
 * the server only if it is older and the two do not belong together. Null otherwise, and if a
 * version cannot be read.
 */
export function olderSide(app: string, server: string): 'app' | 'server' | null {
  const [ours, theirs] = [read(app), read(server)];
  if (!ours || !theirs) return null;
  const order = compare(ours, theirs);
  if (order < 0) return 'app';
  if (order === 0) return null;
  // Below 1.0.0 the minor version counts, from then on the major one.
  const part = ours.numbers[0] === 0 && theirs.numbers[0] === 0 ? 1 : 0;
  return ours.numbers[part] === theirs.numbers[part] ? null : 'server';
}
