import { defineBoot } from '#q-app';

import { storedLanguage } from '@/i18n/language';
import { createAppI18n } from '@/i18n/setup';
import { platform } from '@/platform/platform';

export default defineBoot(({ app }) => {
  app.use(createAppI18n(storedLanguage(), platform().handheld));
  document.documentElement.lang = storedLanguage();
});
