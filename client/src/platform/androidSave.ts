/** Saving files through the system's dialog (design of change android-app, decision 7). */
import type { Platform } from './platform';

// Task 2.5.
export const androidSaving: Pick<Platform, 'saveUrl' | 'saveBlob'> = {
  saveUrl: () => Promise.resolve('failed'),
  saveBlob: () => Promise.resolve('failed'),
};
