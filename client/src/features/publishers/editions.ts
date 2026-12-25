import { getServices } from '@/services';

/** Why a search of a work could not be started (spec: publishers, Searching a work). */
export type SearchProblem = 'no_active_publisher' | 'failed';

export async function startSearch(workId: string): Promise<SearchProblem | null> {
  const { error, response } = await getServices().api.POST(
    '/api/v1/works/{work_id}/publisher-search',
    { params: { path: { work_id: workId } } },
  );
  if (response.ok) return null;
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return detail === 'no_active_publisher' ? detail : 'failed';
}

/** Unlink an edition (`false`), or undo that (`true`); says whether it worked. */
export async function setLinked(
  workId: string,
  publicationId: string,
  linked: boolean,
): Promise<boolean> {
  const api = getServices().api;
  const path = '/api/v1/works/{work_id}/editions/{publication_id}';
  const params = { params: { path: { work_id: workId, publication_id: publicationId } } };
  const { response } = linked ? await api.PUT(path, params) : await api.DELETE(path, params);
  return response.ok;
}
