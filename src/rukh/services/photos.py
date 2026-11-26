"""Profile photos: the photo a student keeps under Documents, shown small on Home, in the sidebar and in Profile.

The photo file stays in the data folder. Pages get a small square copy made on this computer, as a data address, so
no web address can ever load someone else's photo. Photos are never sent to an AI service.
"""

from __future__ import annotations

import base64
import io
import struct
from functools import lru_cache

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import VaultFile

# A photo with more pixels than this is refused before it is decoded (a small file can claim a huge size).
MAX_PIXELS = 40_000_000
MIN_SIDE = 100
SIZES = (96, 256)


class PhotoError(Exception):
    """A photo that cannot be used, with a message safe to show."""


def check(data: bytes) -> None:
    """Refuse a file that is not a usable JPG or PNG photo."""
    from rukh.services.vault import VaultError

    try:
        _square(data, 96)
    except PhotoError as error:
        raise VaultError(str(error)) from error


def _square(data: bytes, size: int) -> bytes:
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in ('JPEG', 'PNG'):
                raise PhotoError('Choose a JPG or PNG photo.')
            width, height = image.size
            if width * height > MAX_PIXELS:
                raise PhotoError('This photo is too large. Choose one under 40 megapixels.')
            if min(width, height) < MIN_SIDE:
                raise PhotoError(f'This photo is too small. Choose one at least {MIN_SIDE} pixels wide and high.')
            image.draft('RGB', (size * 2, size * 2))
            picture = ImageOps.exif_transpose(image).convert('RGB')
            picture = ImageOps.fit(picture, (size, size), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
            out = io.BytesIO()
            picture.save(out, 'JPEG', quality=86, optimize=True)
            return out.getvalue()
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError, struct.error,
            Image.DecompressionBombError) as error:
        # Pillow reports some damaged files as SyntaxError ("broken PNG file") or struct.error.
        raise PhotoError('Rukh could not read this photo. Choose a JPG or PNG file.') from error


@lru_cache(maxsize=256)
def _cached(path: str, mtime: float, size: int) -> str | None:
    from pathlib import Path

    try:
        data = Path(path).read_bytes()
        small = _square(data, size)
    except (OSError, PhotoError):
        return None
    return 'data:image/jpeg;base64,' + base64.b64encode(small).decode('ascii')


def photo_url(user_id: int | None, size: int = 256) -> str | None:
    """A small square copy of the person's profile photo as a data address, or None when there is no photo."""
    if not user_id:
        return None
    from rukh.services import vault

    with session_scope() as session:
        row = session.exec(select(VaultFile).where(VaultFile.user_id == user_id, VaultFile.item_key == 'photo')
                           .order_by(col(VaultFile.uploaded_at).desc())).first()
        stored = row.stored_name if row else None
    if not stored or not stored.endswith(('.jpg', '.png')):
        return None
    path = vault.stored_path(user_id, stored)
    if path is None:
        return None
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    return _cached(str(path), mtime, size if size in SIZES else 256)
