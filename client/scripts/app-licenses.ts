/**
 * The part of THIRD_PARTY_LICENSES.md that lists what the desktop app contains: the client and
 * the crates. quasar.config.ts builds it into the app (spec: client-apps, Licenses in the app).
 */
export function appLicenses(file: string): string {
  const start = file.indexOf('\n## 2. ');
  const end = file.indexOf('\n## 4. ');
  if (start < 0 || end < start) throw new Error('THIRD_PARTY_LICENSES.md: sections 2 and 3');
  return file
    .slice(start, end)
    .replace(/<!--.*?-->\n/g, '')
    .trim();
}
