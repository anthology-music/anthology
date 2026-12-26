/** The folding of the search without a connection (spec: offline, Search in offline content). */
import { describe, expect, it } from 'vitest';

import { matches, words } from '@/features/offline/fold';

import examples from '../../server/tests/search_folding.json';

describe('the folding of the offline search', () => {
  it.each(examples)('folds "$text" as the server does', ({ text, words: expected }) => {
    expect(words(text)).toEqual(expected);
  });

  it('needs every typed word to begin a word', () => {
    const text = words('Kapelle Müller Polarnacht');

    expect(matches(words('muel polar'), text)).toBe(true);
    expect(matches(words('MÜLLER'), text)).toBe(true);
    expect(matches(words('ller'), text)).toBe(false);
    expect(matches(words('müller nacht'), text)).toBe(false);
  });
});
