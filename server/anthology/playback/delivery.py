"""What one target receives of one original: the decision, the address it is fetched from and
the key that names the file (spec: playback, Playback on this device, Delivery to outputs; spec:
offline, Offline quality).

Used by the routes ``/playback/urls`` and ``/playback/progress``, the zone player and
``offline``. Signer, transcoder and
the builder of paths are passed in, so that no request reaches a service.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlencode

from anthology.core.media_urls import IMAGE_PREFIX
from anthology.library.models import AudioFile, AudioFormat
from anthology.playback.media import MEDIA_TYPES, TRANSCODE_MEDIA_TYPE
from anthology.transcoding import delivery as decision
from anthology.transcoding import service as transcoding
from anthology.transcoding.models import TranscodeCacheEntry
from anthology.users.models import BitrateSetting

# Client URLs live at most an hour (spec: sync-protocol, Short-lived client media URLs).
URL_TTL_SECONDS = 3_600
FORMATS = frozenset(audio_format.value for audio_format in AudioFormat)


def known_formats(reported: list[str] | None) -> frozenset[AudioFormat]:
    """The formats a device or zone reported that the server knows."""
    return frozenset(AudioFormat(value) for value in reported or () if value in FORMATS)


@dataclass(frozen=True)
class Choice:
    """What is delivered for an original: itself (no variant) or a transcode."""

    audio_file_id: uuid.UUID
    variant: decision.Variant | None
    format: AudioFormat
    mime_type: str
    original_path: str
    original_size: int

    @property
    def file_key(self) -> str:
        """Names the audio that is received, not the exact bytes: tags and cover inside the
        file may differ (design of change offline-sync, File key)."""
        name = "original" if self.variant is None else self.variant.name
        return f"{self.audio_file_id}-{name}"

    def size_bytes(self, duration_ms: int) -> int:
        """The expected size: the original's, or what the bitrate gives over the duration."""
        if self.variant is None or self.variant.bitrate_kbps is None:
            return self.original_size
        return duration_ms * self.variant.bitrate_kbps // 8


def choose(audio: AudioFile, setting: BitrateSetting, formats: frozenset[AudioFormat]) -> Choice:
    variant = decision.decide(
        decision.Original(
            audio.format, audio.bitrate_kbps, audio.declared_quality, audio.effective_quality
        ),
        setting,
        formats,
    )
    if variant is None:
        delivered = audio.format
        mime_type = MEDIA_TYPES.get(audio.format, "application/octet-stream")
    else:
        delivered, mime_type = variant.format, TRANSCODE_MEDIA_TYPE
    return Choice(audio.id, variant, delivered, mime_type, audio.path, audio.size_bytes)


@dataclass(frozen=True)
class Deliverer:
    path_for: Callable[..., str]
    sign: Callable[[str, uuid.UUID, uuid.UUID, int], dict[str, str]]
    transcoder: transcoding.Transcoder
    # How long the addresses given to clients are valid (``media_url_client_ttl_seconds``).
    client_ttl: int = URL_TTL_SECONDS

    async def address(
        self, track_id: uuid.UUID, choice: Choice, user_id: uuid.UUID, target_id: uuid.UUID
    ) -> str | None:
        """The signed address of what a client receives; its transcode is started here. None
        if that failed."""
        try:
            await self.prepare(choice)
        except transcoding.TranscodeFailed:
            return None
        return self.url(self.path(track_id, choice), user_id, target_id, self.client_ttl)

    def image_url(self, image_id: str, user_id: uuid.UUID, target_id: uuid.UUID) -> str:
        """The 600-pixel JPEG of an image, signed for images only."""
        grant = self.sign(IMAGE_PREFIX, user_id, target_id, self.client_ttl)
        return f"{IMAGE_PREFIX}/{image_id}/600?format=jpeg&{urlencode(grant)}"

    def path(self, track_id: uuid.UUID, choice: Choice) -> str:
        if choice.variant is None:
            return self.path_for("media_original", audio_file_id=str(choice.audio_file_id))
        return self.path_for("media_transcode", track_id=str(track_id), variant=choice.variant.name)

    async def prepare(
        self, choice: Choice, *, background: bool = False
    ) -> TranscodeCacheEntry | None:
        """Start the transcode a choice needs (none for an original). Raises
        ``TranscodeFailed``; None also while a background transcode waits for its turn."""
        if choice.variant is None:
            return None
        return await self.transcoder.ensure(
            choice.audio_file_id, choice.variant, background=background
        )

    def url(self, path: str, user_id: uuid.UUID, target_id: uuid.UUID, ttl_seconds: int) -> str:
        """``path`` signed for one user and one device or zone."""
        return f"{path}?{urlencode(self.sign(path, user_id, target_id, ttl_seconds))}"
