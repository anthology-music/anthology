import type { Schemas } from '@anthology/api-types';
import { computed, inject, onMounted, provide, ref, type InjectionKey, type Ref } from 'vue';

import { getServices } from '@/services';

export type LanguageModelInfo = Schemas['LanguageModelInfoOut'];

const KEY: InjectionKey<Ref<LanguageModelInfo | null>> = Symbol('publisher-language-model');

function uses(info: Ref<LanguageModelInfo | null>) {
  /** Whether the adapter type gives pages to a language model: decided by the server's list,
   * never by the name. */
  const needsModel = (type: string | undefined) => !!type && !!info.value?.adapters.includes(type);
  return {
    /** The configured model, else null. */
    model: computed(() => info.value?.model ?? null),
    needsModel,
    /** The adapter type needs a model and none is configured (spec: publishers, Language
     * model of the installation). */
    missing: (type: string | undefined) => needsModel(type) && !info.value?.model,
  };
}

/** Reads once which model the installation has, for the publisher administration below. */
export function provideLanguageModel() {
  const info = ref<LanguageModelInfo | null>(null);
  provide(KEY, info);
  onMounted(async () => {
    const { data } = await getServices()
      .api.GET('/api/v1/publishers/language-model')
      .catch(() => ({ data: undefined }));
    info.value = data ?? null;
  });
  return uses(info);
}

export function useLanguageModel() {
  return uses(inject(KEY, ref(null)));
}
