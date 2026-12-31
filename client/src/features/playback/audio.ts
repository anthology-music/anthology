/**
 * Why playback failed: `network` (no answer, 502 to 504), `expired` (the address was refused)
 * or `source` (the file is missing or cannot be played).
 */
export type AudioFailure = 'network' | 'expired' | 'source';

/** The part of `HTMLAudioElement` the player uses (tests replace it with a fake). */
export interface AudioLike extends EventTarget {
  src: string;
  currentTime: number;
  readonly duration: number;
  readonly paused: boolean;
  volume: number;
  /** The HTML element's error; missing in fakes. */
  readonly error?: { code: number } | null;
  play(): Promise<void>;
  pause(): void;
  canPlayType(type: string): string;
}

let factory: () => AudioLike = () => new Audio();

export function createAudio(): AudioLike {
  return factory();
}

/** Tests: use another audio element. */
export function setAudioFactory(create: () => AudioLike): void {
  factory = create;
}
