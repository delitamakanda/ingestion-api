import hashlib
from io import BytesIO

import pytest

from ingestion_api.core.storage.upload import (
    UploadLimitExceededError,
    inspect_upload,
    inspect_upload_batch,
    save_upload,
)


def test_inspect_upload():
    content = b"Hello, World!"
    source = BytesIO(content)

    result = inspect_upload(source, max_size=100, chunk_size=4)

    assert result.size == len(content)
    assert result.content_hash == hashlib.sha256(content).hexdigest()

    assert source.tell() == 0  # Ensure the source is reset to the beginning after inspection


def test_upload_exceed_max_size():
    source = BytesIO(b"a" * 101)  # 101 bytes, exceeding the max_size of 100

    with pytest.raises(UploadLimitExceededError):
        inspect_upload(source, max_size=100, chunk_size=16)

    assert source.tell() == 0  # Ensure the source is reset to the beginning after inspection


def test_upload_at_exact_size_limit():
    content = b"a" * 100  # 100 bytes, exactly at the max_size limit
    source = BytesIO(content)

    result = inspect_upload(source, max_size=100, chunk_size=16)

    assert result.size == 100
    assert result.content_hash == hashlib.sha256(content).hexdigest()
    assert source.tell() == 0  # Ensure the source is reset to the beginning after inspection


def test_upload_exceeds_max_files():
    sources = [BytesIO(b"document") for _ in range(11)]  # 11 files, exceeding the max_files of 5

    with pytest.raises(UploadLimitExceededError, match="Number of files exceeds the maximum limit"):
        inspect_upload_batch(sources, max_files=10, max_file_size=100, max_total_size=1000, chunk_size=16)
    assert all(
        source.tell() == 0 for source in sources
    )  # Ensure all sources are reset to the beginning after inspection


def test_upload_exceeds_total_size():
    # Regex pattern did not match.
    sources = [
        BytesIO(b"a" * 60),
        BytesIO(b"b" * 60),
    ]

    with pytest.raises(UploadLimitExceededError, match="Total upload size exceeds the maximum limit"):
        inspect_upload_batch(sources, max_files=10, max_file_size=100, max_total_size=100, chunk_size=16)

    assert all(
        source.tell() == 0 for source in sources
    )  # Ensure all sources are reset to the beginning after inspection


def test_save_upload(tmp_path):
    content = b"Hello, World!"
    source = BytesIO(content)
    destination = tmp_path / "test_file.txt"

    save_upload(source, destination, chunk_size=4)

    assert destination.exists()
    assert destination.read_bytes() == content
    assert source.tell() == 0  # Ensure the source is reset to the beginning after saving
