import type { Schemas } from '@anthology/api-types';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

export type Catalogue = Schemas['CatalogueOut'];
export type CataloguePreview = Schemas['CataloguePreviewOut'];
export type CatalogueUpload = Schemas['CatalogueUploadOut'];
export type CatalogueField = keyof CataloguePreview['columns'];

/** The columns a file can be assigned to, in the order of the dialog; only `title` is needed. */
export const CATALOGUE_FIELDS = [
  'title',
  'composers',
  'arrangers',
  'original_title',
  'instrumentation',
  'grade',
  'duration_sec',
  'order_number',
  'ismn',
  'iswc',
  'link',
] as const satisfies readonly CatalogueField[];

/** The label of a catalogue column (`publishers.fields.<name>`). */
export const FIELD_LABELS: Record<CatalogueField, string> = {
  title: 'title',
  composers: 'composer',
  arrangers: 'arranger',
  original_title: 'original',
  instrumentation: 'instrumentation',
  grade: 'grade',
  duration_sec: 'duration',
  order_number: 'order_number',
  ismn: 'ismn',
  iswc: 'iswc',
  link: 'link',
};

/** A column as spreadsheets name it: A, B, …, Z, AA. */
export function columnName(index: number): string {
  const letter = String.fromCharCode(65 + (index % 26));
  return index < 26 ? letter : columnName(Math.floor(index / 26) - 1) + letter;
}

const MEGABYTE = 1024 * 1024;
const SIZES = ['file_too_large', 'unpacked_too_large'];

/** Why a file or its import was refused, in the user's language, with the exceeded limit. */
export function useCatalogueReasons() {
  const i18n = useI18n();
  const { t, n } = i18n;

  function reason(code: string, limit?: number | null): string {
    const key = `publishers.catalogue.errors.${code}`;
    if (!i18n.te(key)) return t('publishers.errors.failed');
    if (!limit) return t(key);
    return t(key, { limit: n(SIZES.includes(code) ? limit / MEGABYTE : limit) });
  }

  /** For an answer of the server: its `detail` is a code, or a code with its limit. */
  function refusal(error: unknown): string {
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return reason(detail);
    const { code, limit } = (detail ?? {}) as { code?: string; limit?: number };
    return reason(code ?? '', limit);
  }

  return { reason, refusal };
}

const path = (publisherId: string) => ({ publisher_id: publisherId });

export async function readCatalogue(publisherId: string): Promise<Catalogue | null> {
  const { data } = await getServices().api.GET('/api/v1/publishers/{publisher_id}/catalogue', {
    params: { path: path(publisherId) },
  });
  return data ?? null;
}

/** The file is the request body; nothing is imported yet. */
export function uploadCatalogue(publisherId: string, file: File) {
  return getServices().api.POST('/api/v1/publishers/{publisher_id}/catalogue/files', {
    params: { path: path(publisherId), query: { name: file.name } },
    body: file as never,
    bodySerializer: (body: unknown) => body as BodyInit,
    headers: { 'Content-Type': 'application/octet-stream' },
  });
}

/** Without a sheet or a heading row the server chooses them. */
export function previewCatalogue(
  publisherId: string,
  upload: string,
  choice: { sheet?: string | null; headingRow?: number | null },
) {
  return getServices().api.GET('/api/v1/publishers/{publisher_id}/catalogue/files/{upload}', {
    params: {
      path: { ...path(publisherId), upload },
      query: {
        ...(choice.sheet && { sheet: choice.sheet }),
        ...(choice.headingRow && { heading_row: choice.headingRow }),
      },
    },
  });
}

export function importCatalogue(publisherId: string, body: Schemas['CatalogueImportIn']) {
  return getServices().api.POST('/api/v1/publishers/{publisher_id}/catalogue/import', {
    params: { path: path(publisherId) },
    body,
  });
}
