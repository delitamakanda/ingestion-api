import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


class UploadLimitExceededError(Exception):
    """Raised when the upload limit is exceeded."""



@dataclass(frozen=True)
class UploadMetadata:
    size: int
    content_hash: str


def inspect_upload(
    source: BinaryIO,
    max_size: int,
    chunk_size: int,
) -> UploadMetadata:
    if max_size < 1 or chunk_size < 1:
        raise ValueError("max_size and chunk_size must be positive integers.")
    digest = hashlib.sha256()
    size = 0

    source.seek(0)

    try:
        while chunk := source.read(chunk_size):
            size += len(chunk)
            if size > max_size:
                raise UploadLimitExceededError(f"Upload size exceeds the maximum limit of {max_size} bytes.")
            digest.update(chunk)
    finally:
        source.seek(0)

    return UploadMetadata(size=size, content_hash=digest.hexdigest())


def inspect_upload_batch(
    sources: list[BinaryIO],
    *,
    max_files: int,
    max_file_size: int,
    max_total_size: int,
    chunk_size: int,
) -> list[UploadMetadata]:
    if len(sources) > max_files:
        raise UploadLimitExceededError(f"Number of files exceeds the maximum limit of {max_files}.")
    metadata = []
    total_size = 0
    for source in sources:
        result = inspect_upload(source, max_size=max_file_size, chunk_size=chunk_size)
        total_size += result.size
        if total_size > max_total_size:
            raise UploadLimitExceededError(f"Total upload size exceeds the maximum limit of {max_total_size} bytes.")
        metadata.append(result)
    return metadata


def save_upload(source: BinaryIO, destination: Path, *, chunk_size: int) -> None:
    """Save the uploaded file to the specified destination."""
    source.seek(0)
    try:
        with destination.open(mode="xb") as target:
            try:
                shutil.copyfileobj(source, target, length=chunk_size)
            except BaseException:
                target.close()
                destination.unlink(missing_ok=True)
                raise
    finally:
        source.seek(0)
