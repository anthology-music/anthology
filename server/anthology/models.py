"""Registry of all SQLAlchemy models so that ``Base.metadata`` is complete (used by Alembic).

Add the ``models`` module of every new domain here.
"""

from anthology.client_apps import models as client_apps
from anthology.core import changes, language_model, request_slots, services
from anthology.covers import models as covers
from anthology.jobs import models as jobs
from anthology.library import models as library
from anthology.library_import import models as library_import
from anthology.metadata_lookup import models as metadata_lookup
from anthology.offline import models as offline
from anthology.personal_data import models as personal_data
from anthology.playback import models as playback
from anthology.publishers import models as publishers
from anthology.quality_analysis import models as quality_analysis
from anthology.review import models as review
from anthology.search import index as search_index  # installs the document maintenance
from anthology.search import models as search
from anthology.sources import models as sources
from anthology.tagging import models as tagging
from anthology.transcoding import invalidation as transcoding_invalidation  # installs it
from anthology.transcoding import models as transcoding
from anthology.users import models as users
from anthology.works import models as works

__all__ = [
    "changes",
    "client_apps",
    "covers",
    "jobs",
    "language_model",
    "library",
    "library_import",
    "metadata_lookup",
    "offline",
    "personal_data",
    "playback",
    "publishers",
    "quality_analysis",
    "request_slots",
    "review",
    "search",
    "search_index",
    "services",
    "sources",
    "tagging",
    "transcoding",
    "transcoding_invalidation",
    "users",
    "works",
]
