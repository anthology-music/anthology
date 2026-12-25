import { enableAutoUnmount } from '@vue/test-utils';
import { afterEach } from 'vitest';

import { setPlatform, webPlatform } from '@/platform/platform';

// Unmounting stops the timers of open dialogs, which otherwise fire after jsdom is gone.
enableAutoUnmount(afterEach);

// jsdom lacks browser APIs that Quasar's layout uses.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;

// A test that runs as another platform does not leak it into the next one.
afterEach(() => setPlatform(webPlatform));
