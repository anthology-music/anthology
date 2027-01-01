"""Schemas of covers."""

from datetime import datetime

from pydantic import BaseModel


class ImageGrant(BaseModel):
    """Query parameters valid for every image URL below ``prefix`` for this device:
    ``{prefix}/{image_id}/{size}?{params}``."""

    prefix: str
    params: dict[str, str]
    expires_at: datetime
