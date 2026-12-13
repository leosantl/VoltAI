from app.config import settings
from app.storage.base import FileStorage
from app.storage.local import LocalFileStorage

_file_storage: FileStorage | None = None


def get_file_storage() -> FileStorage:
    global _file_storage
    if _file_storage is None:
        _file_storage = LocalFileStorage(base_dir=settings.file_storage_dir)
    return _file_storage


def _reset_file_storage_for_tests() -> None:
    global _file_storage
    _file_storage = None
