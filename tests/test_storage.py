from pathlib import Path

import pytest

from textbook_pipeline.storage import FileObjectStore


def test_file_store_writes_atomically(tmp_path: Path) -> None:
    store = FileObjectStore(tmp_path)
    uri = store.put_bytes("documents/one/file.txt", b"content", "text/plain")

    assert uri.startswith("file://")
    assert store.get_bytes("documents/one/file.txt") == b"content"
    assert not list(tmp_path.rglob("*.tmp"))


@pytest.mark.parametrize("key", ["../secret", "/absolute", "safe/../../escape"])
def test_file_store_rejects_unsafe_keys(tmp_path: Path, key: str) -> None:
    store = FileObjectStore(tmp_path)
    with pytest.raises(ValueError, match="unsafe object key"):
        store.put_bytes(key, b"content", "text/plain")
