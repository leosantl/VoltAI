import logging
from app.notifications.email_sender import EmailSender, LogEmailSender


def test_log_email_sender_is_an_email_sender():
    assert issubclass(LogEmailSender, EmailSender)


def test_log_email_sender_records_every_send_and_logs_it(caplog):
    sender = LogEmailSender()
    with caplog.at_level(logging.INFO, logger="voltai.email_stub"):
        sender.send(to="user@example.com", subject="Alerta crítico", body="Integração caiu")
    assert len(sender.sent) == 1
    assert sender.sent[0] == {
        "to": "user@example.com", "subject": "Alerta crítico", "body": "Integração caiu",
    }
    assert any("user@example.com" in record.message for record in caplog.records)
    assert any("DEV-MODE STUB" in record.message for record in caplog.records)
