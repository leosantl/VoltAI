from pathlib import Path
from app.storage.base import FileStorage


class LocalFileStorage(FileStorage):
    """Dev-mode object storage backend: writes under a local directory on disk.
    See ADR-0006 — this is a deliberate, reversible stand-in for the S3-compatible
    (MinIO dev / S3-R2 prod) storage `architecture.md` already decided on, not a
    contradiction of it; swapping in an `S3FileStorage` later needs no caller changes.
    """

    def __init__(self, base_dir: str):
        self.base_dir = Path(base_dir)

    def _path_for(self, key: str) -> Path:
        path = self.base_dir / key
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def save(self, key: str, content: bytes) -> None:
        self._path_for(key).write_bytes(content)

    def load(self, key: str) -> bytes:
        return self._path_for(key).read_bytes()
