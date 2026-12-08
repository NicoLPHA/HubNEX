"""The outgoing connection is always encrypted before the password is sent."""

import smtplib

import pytest

from hubnex.config import MailSettings
from hubnex.integrations.mail import MailClient


class FakeSMTP:
    calls: list = []
    starttls_error = None

    def __init__(self, host, port, **kw):
        self.calls.append(("plain", port))

    def starttls(self, context=None):
        if self.starttls_error:
            raise self.starttls_error
        assert context is not None and context.check_hostname
        self.calls.append("starttls")

    def close(self):
        self.calls.append("close")


class FakeSSL(FakeSMTP):
    def __init__(self, host, port, context=None, **kw):
        assert context is not None and context.check_hostname
        self.calls.append(("ssl", port))


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSSL)
    FakeSMTP.calls, FakeSMTP.starttls_error = [], None
    return FakeSMTP


def client(port):
    return MailClient(MailSettings(user="a@b.c", password="x", imap_host="h", smtp_host="s", smtp_port=port))


def test_port_587_uses_starttls(smtp):
    client(587)._smtp()
    assert smtp.calls == [("plain", 587), "starttls"]


def test_port_465_uses_ssl(smtp):
    client(465)._smtp()
    assert smtp.calls == [("ssl", 465)]


def test_no_connection_without_encryption(smtp):
    smtp.starttls_error = smtplib.SMTPNotSupportedError("no STARTTLS")
    with pytest.raises(smtplib.SMTPNotSupportedError):
        client(587)._smtp()
    assert smtp.calls == [("plain", 587), "close"]
