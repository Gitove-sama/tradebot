"""Never contact a user Telegram account during tests."""

import pytest


@pytest.fixture(autouse=True)
def offline_notifications(monkeypatch):
    for key in ("TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(key, raising=False)
