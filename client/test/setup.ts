import { enableAutoUnmount } from '@vue/test-utils';
import { afterEach } from 'vitest';

// Unmounting stops the timers of open dialogs, which otherwise fire after jsdom is gone.
enableAutoUnmount(afterEach);

// jsdom lacks browser APIs that Quasar's layout uses.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;
