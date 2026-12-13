import uuid


def test_local_file_storage_roundtrips_content(tmp_path):
    from app.storage.local import LocalFileStorage
    storage = LocalFileStorage(base_dir=str(tmp_path))
    key = f"org/{uuid.uuid4()}/readings.csv"
    storage.save(key, b"meter_serial_number,ts,value,unit,reading_type\n")
    assert storage.load(key) == b"meter_serial_number,ts,value,unit,reading_type\n"


def test_local_file_storage_creates_intermediate_directories(tmp_path):
    from app.storage.local import LocalFileStorage
    storage = LocalFileStorage(base_dir=str(tmp_path))
    storage.save("a/b/c/file.txt", b"hello")
    assert (tmp_path / "a" / "b" / "c" / "file.txt").read_bytes() == b"hello"
