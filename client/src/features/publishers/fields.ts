import { useI18n } from 'vue-i18n';

const DETAIL = 'detail_';

/** Labels of adapter types and configuration fields; what the client does not know (a plugin)
 * shows its name. */
export function useFieldNames() {
  const i18n = useI18n();
  const { t } = i18n;

  function known(name: string): string {
    return i18n.te(`publishers.fields.${name}`) ? t(`publishers.fields.${name}`) : name;
  }

  function fieldName(name: string): string {
    return name.startsWith(DETAIL)
      ? t('publishers.fields.detail', { field: known(name.slice(DETAIL.length)) })
      : known(name);
  }

  function adapterLabel(type: string): string {
    return i18n.te(`publishers.adapters.${type}`) ? t(`publishers.adapters.${type}`) : type;
  }

  return { fieldName, adapterLabel };
}
