"""The message an `email.send` payload builds (core.mail)."""

from core import mail

DATE = mail._PLACEHOLDER_DATE


def message(payload):
    return mail.email_message(
        payload,
        [],
        message_id=mail.message_id("key", "valor@valor.test"),
        sender="valor@valor.test",
        date=DATE,
    )


def test_subject_line_breaks_collapse_to_spaces():
    """A subject with a line feed builds and sends as one header line, so the
    size check measures the same message the performer sends."""
    msg = message({"to": ["client@example.com"], "subject": "a\nb", "body": "hello"})
    assert msg["Subject"] == "a b"


def test_subject_crlf_collapses_and_the_message_sizes():
    payload = {"to": ["client@example.com"], "subject": "a\r\n\r\nb", "body": "hello"}
    msg = message(payload)
    assert msg["Subject"] == "a b"
    assert b"Subject: a b\r\n" in mail.serialized(msg)
    assert mail.email_encoded_bytes(payload, []) > 0
