import type { AudioLike } from '@/features/playback/audio';

/** The `<audio>` element of the player, driven by the test. */
export class FakeAudio extends EventTarget implements AudioLike {
  src = '';
  currentTime = 0;
  duration = Number.NaN;
  paused = true;
  volume = 1;
  plays = 0;

  play(): Promise<void> {
    this.plays += 1;
    if (this.paused) {
      this.paused = false;
      this.dispatchEvent(new Event('play'));
    }
    return Promise.resolve();
  }

  pause(): void {
    if (!this.paused) {
      this.paused = true;
      this.dispatchEvent(new Event('pause'));
    }
  }

  canPlayType(type: string): string {
    if (type.includes('aiff')) return '';
    return type === 'audio/flac' ? 'maybe' : 'probably';
  }

  /** The browser loaded the file's metadata. */
  loaded(seconds = 240): void {
    this.duration = seconds;
    this.dispatchEvent(new Event('durationchange'));
    this.dispatchEvent(new Event('loadedmetadata'));
  }

  emit(type: string): void {
    this.dispatchEvent(new Event(type));
  }
}
