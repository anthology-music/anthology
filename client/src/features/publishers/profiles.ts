import type { Schemas } from '@anthology/api-types';
import { useI18n } from 'vue-i18n';

import { useFieldNames } from './fields';

export type ProfileRead = Schemas['ProfileReadOut'];
export type ProfileComparison = Schemas['ProfileCompareOut'];
export type ProfileChange = Schemas['ProfileChangeOut'];
export type Plugin = Schemas['PluginOut'];

/** The server's limit for a profile document. */
export const MAX_PROFILE_BYTES = 65_536;

/** The `detail` of a failed request. */
export function detailOf(error: unknown): unknown {
  return (error as { detail?: unknown } | undefined)?.detail;
}

/** The identifier and version of `id@version`. */
export function profileVersion(reference: string): { id: string; version: string } {
  const at = reference.lastIndexOf('@');
  return { id: reference.slice(0, at), version: reference.slice(at + 1) };
}

type Detail = {
  code?: string;
  field?: string;
  reason?: string;
  adapter_type?: string;
  host?: string;
  status?: number;
  version?: number;
};

/** Why the server refused something about a profile, as text. */
export function useRefusals() {
  const i18n = useI18n();
  const { t } = i18n;
  const { fieldName } = useFieldNames();

  function reason(code: string | undefined): string {
    const key = `publishers.errors.reasons.${code}`;
    return i18n.te(key) ? t(key) : String(code ?? '');
  }

  function refusalText(detail: unknown): string {
    const found: Detail =
      typeof detail === 'string' ? { code: detail } : ((detail as Detail | undefined) ?? {});
    const { code, field, host } = found;
    if (code === 'duplicate_name') return t('publishers.errors.duplicate_name');
    if (code === 'invalid_profile' || code === 'invalid_config') {
      const values = { field: field ? fieldName(field) : '', reason: reason(found.reason) };
      return t(`publishers.profile.errors.${field ? code : 'invalid_entry'}`, values);
    }
    if (code === 'refused_address' && !host) {
      return t('publishers.profile.errors.refused_redirect');
    }
    const key = `publishers.profile.errors.${code}`;
    if (!i18n.te(key)) return t('publishers.errors.failed');
    return t(key, {
      adapter: found.adapter_type ?? '',
      host: host ?? '',
      status: found.status ?? '',
      version: found.version ?? '',
    });
  }

  return { refusalText };
}
