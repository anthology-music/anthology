/**
 * Back on Android (spec: client-apps, Android app > Back): it closes an open dialog or menu,
 * then goes back in the history, then leaves the app.
 */
import { platform } from '@/platform/platform';

/** Quasar closes its topmost dialog or menu on Escape, unless it must be answered. */
function pressEscape(): void {
  for (const type of ['keydown', 'keyup']) {
    window.dispatchEvent(new KeyboardEvent(type, { key: 'Escape', keyCode: 27 }));
  }
}

export function useBack(router: { back(): void }): void {
  const { back } = platform();
  if (!back) return;
  void back.listen(() => {
    if (document.querySelector('.q-dialog, .q-menu')) pressEscape();
    // The history remembers whether there is a page before this one.
    else if ((history.state as { back?: string | null } | null)?.back) router.back();
    else void back.leave();
  });
}
