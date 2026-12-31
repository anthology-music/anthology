/** What a phone or tablet shows differently from a computer. */
import { afterEach, describe, expect, it } from 'vitest';

import { setAudioFactory } from '@/features/playback/audio';
import messages from '@/i18n';
import { createAppI18n } from '@/i18n/setup';
import { setPlatform, webPlatform } from '@/platform/platform';

import { FakeAudio } from './fakeAudio';
import { playerWorld } from './playerWorld';

afterEach(() => {
  setPlatform(webPlatform);
  setAudioFactory(() => new Audio());
});

/** The texts of a language by their keys. */
function keys(tree: object, prefix = ''): [string, string][] {
  return Object.entries(tree).flatMap(([name, value]) =>
    typeof value === 'string'
      ? [[prefix + name, value] as [string, string]]
      : keys(value as object, `${prefix}${name}.`),
  );
}

/** About the apps one downloads for a computer: true on a phone too. */
const ABOUT_COMPUTERS = ['apps.intro', 'apps.forYou'];
const COMPUTER = /computer|(?<!\p{L})Rechner(?!\p{L}*name)/iu;

describe('on a phone or tablet', () => {
  it.each(['de', 'en'] as const)('no text says "computer" (%s)', (language) => {
    const { t } = createAppI18n(language, true).global;

    const found = keys(messages[language])
      .map(([key]) => key)
      .filter((key) => !ABOUT_COMPUTERS.includes(key))
      .filter((key) => COMPUTER.test(String((t as (k: string) => string)(key))));

    expect(found).toEqual([]);
  });

  it('keeps the texts of a computer elsewhere', () => {
    createAppI18n('en', true);

    expect(createAppI18n('en').global.t('offline.empty')).toContain('computer');
  });

  it.each([
    [true, 1],
    [false, 0],
  ])(
    'has a volume slider only where the app sets the volume (%s)',
    async (volumeControl, sliders) => {
      setPlatform({ ...webPlatform, volumeControl });
      const world = await playerWorld(new FakeAudio());
      await world.serve();

      expect(world.wrapper.findAll('.player-bar__track')).toHaveLength(1);
      expect(world.wrapper.findAll('.player-bar__volume')).toHaveLength(sliders);
    },
  );
});
