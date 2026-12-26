/** What the interface says about a marked album or playlist (spec: offline, Storage space). */
export interface MarkStatus {
  /** Tracks of the mark, and those of them that have a stored file. */
  total: number;
  stored: number;
  /** Bytes that did not fit into the limit. */
  missingBytes: number;
  /** Stored copies that are not the current ones. */
  outdated: number;
  /** Tracks the server cannot deliver. */
  unavailable: number;
}
