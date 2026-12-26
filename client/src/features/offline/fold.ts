/**
 * The folding of texts for the search without a connection. It is that of the server
 * (`server/anthology/search/normalize.py`); both are tested against the same examples.
 */
const GERMAN: Record<string, string> = {
  ä: 'ae',
  ö: 'oe',
  ü: 'ue',
  Ä: 'Ae',
  Ö: 'Oe',
  Ü: 'Ue',
  ß: 'ss',
  ẞ: 'SS',
};

/** The folded words of `text`. */
export function words(text: string): string[] {
  const folded = text
    .replace(/[äöüÄÖÜßẞ]/g, (letter) => GERMAN[letter]!)
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase();
  return folded.split(/[^0-9a-z]+/).filter(Boolean);
}

/** Every typed word is the beginning of one of the words. */
export function matches(query: string[], text: string[]): boolean {
  return query.every((typed) => text.some((word) => word.startsWith(typed)));
}
