/**
 * The part of THIRD_PARTY_LICENSES.md that lists what an installed app contains: the client, and
 * the crates of the desktop app or the packages and modules of the Android app. quasar.config.ts
 * builds it into the app (spec: client-apps, Licenses in the app; Package of the Android app).
 */
export function appLicenses(file: string, app: 'desktop' | 'android' = 'desktop'): string {
  const section = (number: number) => {
    const start = file.indexOf(`\n## ${number}. `);
    const end = file.indexOf('\n## ', start + 1);
    if (start < 0 || end < 0) throw new Error(`THIRD_PARTY_LICENSES.md: section ${number}`);
    return file
      .slice(start, end)
      .replace(/<!--.*?-->\n/g, '')
      .trim();
  };
  return [2, app === 'desktop' ? 3 : 4].map(section).join('\n\n');
}
