import type { PublisherRow, Schemas } from '@anthology/api-types';

export type Publisher = Schemas['PublisherOut'];
export type Adapter = Schemas['AdapterOut'];
export type ConfigField = Schemas['ConfigFieldOut'];
export type TestResult = Schemas['TestOut'];
export type { PublisherRow };

/** Status with an icon and a text, never colour alone (client/AGENTS.md). */
export const publisherIcons: Record<PublisherRow['status'], string> = {
  active: 'check_circle',
  inactive: 'pause_circle',
  unavailable: 'extension_off',
};

/** A new test search or the terms are missing, or the adapter is (spec: publishers,
 * Activation gate). */
export type Obstacle = 'unavailable' | 'testRequired' | 'testRunning';

export function obstacle(publisher: Publisher, test: TestResult | null): Obstacle | null {
  if (publisher.status === 'unavailable') return 'unavailable';
  if (test?.state === 'running') return 'testRunning';
  if (test?.state !== 'ok' || test.config_version !== publisher.config_version) {
    return 'testRequired';
  }
  return null;
}

/** An address that may be shown as a link: never `javascript:` or the like. */
export function webLink(url: string | null): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null;
}

/** Seconds as `4:30` or `1:02:05`. */
export function playingTime(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = String(seconds % 60).padStart(2, '0');
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

export function formatDate(value: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  );
}
