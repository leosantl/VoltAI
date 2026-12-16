import logging
from abc import ABC, abstractmethod

logger = logging.getLogger("voltai.email_stub")


class EmailSender(ABC):
    """ADR-0024: the real-send boundary. `LogEmailSender` is V1's only implementation -- a
    clearly-labeled, dev-mode stand-in (mirrors `LocalFileStorage`'s own precedent, ADR-0006),
    never a silent no-op. Picking a real SMTP/transactional-email provider remains the client's
    infrastructure decision (unchanged from ADR-0017)."""

    @abstractmethod
    def send(self, to: str, subject: str, body: str) -> None:
        ...


class LogEmailSender(EmailSender):
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, to: str, subject: str, body: str) -> None:
        logger.info("DEV-MODE STUB email to=%s subject=%r body=%r -- no real SMTP configured "
                    "(ADR-0024)", to, subject, body)
        self.sent.append({"to": to, "subject": subject, "body": body})
