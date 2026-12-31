import { flushPromises, mount } from '@vue/test-utils';
import { QDialog, Quasar } from 'quasar';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { defineComponent, h, ref } from 'vue';

import { useBack } from '@/features/client-apps/back';
import { setPlatform, webPlatform } from '@/platform/platform';

function app() {
  const open = ref(false);
  const router = { back: vi.fn() };
  let pressed = () => {};
  const leave = vi.fn(() => Promise.resolve());
  setPlatform({
    ...webPlatform,
    back: {
      listen: (listener) => {
        pressed = listener;
        return Promise.resolve();
      },
      leave,
    },
  });
  mount(
    defineComponent(() => {
      useBack(router);
      return () =>
        h(
          QDialog,
          {
            modelValue: open.value,
            'onUpdate:modelValue': (value: boolean) => (open.value = value),
          },
          () => h('div', 'question'),
        );
    }),
    { global: { plugins: [Quasar] }, attachTo: document.body },
  );
  return { open, router, leave, back: () => pressed() };
}

/** vue-router notes the page before this one in the history's state. */
const at = (before: string | null) => history.replaceState({ back: before }, '');

afterEach(() => {
  setPlatform(webPlatform);
  history.replaceState(null, '');
  document.body.innerHTML = '';
});

describe('Back on Android', () => {
  // @scenario client-apps > Android app > Back
  it('closes an open dialog and stays, and at the first page leaves the app', async () => {
    const { open, router, leave, back } = app();
    at('/local');
    open.value = true;
    await flushPromises();

    back();
    await flushPromises();

    expect(open.value).toBe(false);
    expect(router.back).not.toHaveBeenCalled();
    expect(leave).not.toHaveBeenCalled();

    // The dialog has left the page, after its transition.
    await vi.waitFor(() => expect(document.querySelector('.q-dialog')).toBeNull());
    at(null);
    back();

    expect(leave).toHaveBeenCalledOnce();
    expect(router.back).not.toHaveBeenCalled();
  });

  it('goes back to the page before', () => {
    const { router, leave, back } = app();
    at('/local');

    back();

    expect(router.back).toHaveBeenCalledOnce();
    expect(leave).not.toHaveBeenCalled();
  });
});
