def test_get_file_storage_returns_same_local_instance_on_repeat_calls():
    from app.storage import get_file_storage, _reset_file_storage_for_tests
    from app.storage.local import LocalFileStorage

    _reset_file_storage_for_tests()
    first = get_file_storage()
    second = get_file_storage()
    assert first is second
    assert isinstance(first, LocalFileStorage)
