# backend/tests/test_storage_base.py
import pytest


def test_file_storage_is_abstract_and_defines_save_and_load():
    from app.storage.base import FileStorage
    with pytest.raises(TypeError):
        FileStorage()  # cannot instantiate the abstract base directly
    assert hasattr(FileStorage, "save")
    assert hasattr(FileStorage, "load")
