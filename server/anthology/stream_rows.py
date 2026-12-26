"""Registry of typed stream rows, published with the sync message schema.

Add the row schema of every stream that has one here; client types are generated from it.
"""

from pydantic import BaseModel

from anthology.library.schemas import (
    LibraryArtistRow,
    LibraryIdentificationRow,
    LibraryReleaseRow,
    LibraryStorageRow,
    LibrarySupersededRow,
    LibraryTrackRow,
    MaintenanceFindingRow,
    MaintenanceRunRow,
)
from anthology.library_import.schemas import LibraryImportRow
from anthology.offline.schemas import OfflineMarkRow
from anthology.personal_data.schemas import (
    FavoriteRow,
    PlaylistEntryRow,
    PlaylistFolderRow,
    PlaylistRow,
    PlayRow,
)
from anthology.playback.schemas import PlaybackOutputRow, PlayQueueEntryRow, PlayQueueStateRow
from anthology.publishers.schemas import PublisherRow, PublisherSearchRow, WorkEditionRow
from anthology.quality_analysis.schemas import QualitySummaryRow
from anthology.review import schemas as review
from anthology.review.schemas import ReviewItemRow
from anthology.sources.schemas import OrderItemRow, OrderRow, SourceServiceRow
from anthology.tagging.edits import ChangeSetRow
from anthology.works.schemas import (
    PersonRow,
    PersonWorkRow,
    RecordingWorkRow,
    WorkContainerRow,
    WorkContentRow,
    WorkDetailRow,
    WorkRecordingRow,
    WorkRow,
)

ROW_SCHEMAS: dict[str, type[BaseModel]] = {
    "library.artists": LibraryArtistRow,
    "library.artist": LibraryArtistRow,
    "library.releases": LibraryReleaseRow,
    "library.release": LibraryReleaseRow,
    "library.artist.releases": LibraryReleaseRow,
    "library.release.tracks": LibraryTrackRow,
    "library.tracks": LibraryTrackRow,
    "library.superseded": LibrarySupersededRow,
    "library.identification": LibraryIdentificationRow,
    "library.storage": LibraryStorageRow,
    "library.maintenance": MaintenanceRunRow,
    "library.maintenance.findings": MaintenanceFindingRow,
    "library_import.imports": LibraryImportRow,
    "quality_analysis.summary": QualitySummaryRow,
    "review.items": ReviewItemRow,
    "tagging.changes": ChangeSetRow,
    "tagging.conflicts": ReviewItemRow,
    "search.artists": LibraryArtistRow,
    "search.releases": LibraryReleaseRow,
    "search.tracks": LibraryTrackRow,
    "playback.queue": PlayQueueEntryRow,
    "playback.state": PlayQueueStateRow,
    "playback.outputs": PlaybackOutputRow,
    "personal.playlists": PlaylistRow,
    "personal.playlist_folders": PlaylistFolderRow,
    "personal.playlist.entries": PlaylistEntryRow,
    "personal.favorites": FavoriteRow,
    "personal.history": PlayRow,
    "offline.marks": OfflineMarkRow,
    "sources.services": SourceServiceRow,
    "sources.orders": OrderRow,
    "sources.order.items": OrderItemRow,
    "works.list": WorkRow,
    "works.work": WorkDetailRow,
    "works.work.contents": WorkContentRow,
    "works.work.containers": WorkContainerRow,
    "works.work.recordings": WorkRecordingRow,
    "works.recording": RecordingWorkRow,
    "works.persons": PersonRow,
    "works.person": PersonRow,
    "works.person.works": PersonWorkRow,
    "search.works": WorkRow,
    "publishers.list": PublisherRow,
    "publishers.editions": WorkEditionRow,
    "publishers.searches": PublisherSearchRow,
}

# Typed content of row fields that differ per row kind (the evidence and proposal of each
# review entry type); clients read them by the row's type.
PART_SCHEMAS: dict[str, type[BaseModel]] = {
    "review.recording_match.evidence": review.RecordingMatchEvidence,
    "review.recording_match.proposal": review.RecordingMatchProposal,
    "review.musicbrainz_suggestion.evidence": review.MusicBrainzSuggestionEvidence,
    "review.musicbrainz_suggestion.proposal": review.MusicBrainzSuggestionProposal,
    "review.import_title.evidence": review.ImportTitleEvidence,
    "review.import_replacement.evidence": review.ImportReplacementEvidence,
    "review.import.proposal": review.ImportProposal,
    "review.quality_finding.evidence": review.QualityFindingEvidence,
    "review.quality_finding.proposal": review.QualityFindingProposal,
    "review.tag_conflict.evidence": review.TagConflictEvidence,
    "review.tag_conflict.proposal": review.TagConflictProposal,
    "review.work_assignment.evidence": review.WorkAssignmentEvidence,
    "review.work_assignment.proposal": review.WorkAssignmentProposal,
}
