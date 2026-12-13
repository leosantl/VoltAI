from abc import ABC, abstractmethod


class FileStorage(ABC):
    """Object storage interface (ADR-0006). Callers depend only on this contract;
    `LocalFileStorage` (dev-mode) and a future `S3FileStorage` are interchangeable behind it.
    """

    @abstractmethod
    def save(self, key: str, content: bytes) -> None:
        ...

    @abstractmethod
    def load(self, key: str) -> bytes:
        ...
