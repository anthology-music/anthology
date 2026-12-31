import { createI18n } from 'vue-i18n';

import handheldTexts from './handheld';
import messages, { defaultLocale, fallbackLocale } from './index';

export type MessageLanguages = keyof typeof messages;
export type MessageSchema = (typeof messages)['de'];

/* eslint-disable @typescript-eslint/no-empty-object-type */
declare module 'vue-i18n' {
  export interface DefineLocaleMessage extends MessageSchema {}
  export interface DefineDateTimeFormat {}
  export interface DefineNumberFormat {}
}
/* eslint-enable @typescript-eslint/no-empty-object-type */

/** `handheld`: the app runs on a phone or tablet, whose texts do not say "computer". */
export function createAppI18n(locale: MessageLanguages = defaultLocale, handheld = false) {
  const i18n = createI18n<{ message: MessageSchema }, MessageLanguages>({
    locale,
    fallbackLocale,
    legacy: false,
    // A copy of its own: merging changes it.
    messages: structuredClone(messages),
  });
  if (handheld) {
    for (const [language, texts] of Object.entries(handheldTexts)) {
      i18n.global.mergeLocaleMessage(language as MessageLanguages, texts);
    }
  }
  return i18n;
}
