/**
 * A plain note instead of an empty window while the app waits before it is mounted: the
 * system may ask the user to unlock the credential store first.
 */
import messages from '@/i18n';
import { storedLanguage } from '@/i18n/language';

export const WAITING_NOTE_AFTER_MS = 1_000;

export async function withWaitingNote<T>(wait: Promise<T>): Promise<T> {
  let note = null as HTMLElement | null;
  const timer = setTimeout(() => {
    const language = storedLanguage();
    note = document.createElement('p');
    note.lang = language;
    note.setAttribute('role', 'status');
    note.dataset.testid = 'waiting-note';
    note.style.padding = '2rem';
    note.style.textAlign = 'center';
    // Before the interface and its translations exist.
    note.textContent = messages[language].signInNotKept.waiting;
    document.body.append(note);
  }, WAITING_NOTE_AFTER_MS);
  try {
    return await wait;
  } finally {
    clearTimeout(timer);
    note?.remove();
  }
}
