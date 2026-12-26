/** Whether app and server belong together (spec: client-apps, Versions of app and server). */

/** The side that is older; null if both belong together or a version cannot be read. */
export function olderSide(app: string, server: string): 'app' | 'server' | null {
  const numbers = (version: string) => /^(\d+)\.(\d+)/.exec(version)?.slice(1).map(Number);
  const [ours, theirs] = [numbers(app), numbers(server)];
  if (!ours || !theirs) return null;
  // Below 1.0.0 the minor version counts, from then on the major one.
  const part = ours[0] === 0 && theirs[0] === 0 ? 1 : 0;
  if (ours[part] === theirs[part]) return null;
  return ours[part]! < theirs[part]! ? 'app' : 'server';
}
