"""Offline Telegram and scheduler tests."""

from unittest.mock import Mock

import pytest
import requests

from tradebot import runner
from tradebot.config import Config
from tradebot.execution import Fill
from tradebot.notify import Telegram
from tradebot.state import State


@pytest.fixture
def ledger(tmp_path):
    state = State(tmp_path / "local.sqlite", Config())
    state.notifications = True
    yield state
    state.db.close()


@pytest.fixture
def bot(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12")
    monkeypatch.setenv("TELEGRAM_TOKEN", "TEST_ONLY")
    monkeypatch.setattr("tradebot.notify.time.sleep", Mock())
    return Telegram("paper")


def test_private_commands_only(bot, ledger):
    def update(i, user, chat, command, kind="private"):
        return {
            "update_id": i,
            "message": {
                "chat": {"type": kind, "id": chat},
                "from": {"id": user},
                "text": command,
            },
        }

    bot._request = Mock(
        return_value={
            "result": [
                update(1, 12, 13, "/positions"),
                update(2, 13, 12, "/positions"),
                update(3, 12, 12, "/positions", "group"),
                update(4, 12, 12, "/buy"),
                update(5, 12, 12, "/status"),
            ]
        }
    )
    bot.send = Mock()
    bot.poll(ledger)
    assert bot.offset == 6
    bot.send.assert_called_once()
    assert "المتاح" in bot.send.call_args.args[0]
    bot._request.return_value = {"result": [update(6, 12, 12, "/positions")]}
    bot.poll(ledger)
    assert "مراكز مفتوحة" in bot.send.call_args.args[0]


def test_alerts_and_throttle(bot, ledger, monkeypatch):
    post = Mock()
    post.return_value.json.return_value = {"ok": True}
    monkeypatch.setattr(requests, "post", post)
    with ledger.db:
        ledger.settle("a", "BTC", "buy", 1, Fill(1, 100, {}))
        ledger.settle("b", "BTC", "sell", 2, Fill(1, 90, {"USDT": 1}))
        ledger.db.execute("UPDATE account SET cash=7000")
        ledger.mark({})
    bot.flush(ledger)
    messages = [call.kwargs["json"]["text"] for call in post.call_args_list]
    assert len(messages) == 3
    assert messages[0].startswith("[محاكاة] شراء")
    assert "بيع" in messages[1] and "-11.00" in messages[1]
    assert "توقف" in messages[2]
    import time

    assert time.sleep.call_count == 2
    bot.flush(ledger)
    assert post.call_count == 3


def test_failure_private_and_retry(bot, ledger, monkeypatch, caplog):
    with ledger.db:
        ledger.queue("تنبيه")
    monkeypatch.setattr(
        requests, "post", Mock(side_effect=requests.Timeout("TEST_ONLY"))
    )
    bot.flush(ledger)
    assert "TEST_ONLY" not in caplog.text
    assert ledger.db.execute("SELECT count(*) FROM outbox").fetchone() == (1,)
    assert not Telegram("paper", demo=True).enabled


def test_loop_once_per_candle(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wait = Mock(side_effect=[None, KeyboardInterrupt])
    monkeypatch.setattr(runner, "wait_until", wait)
    with pytest.raises(KeyboardInterrupt):
        runner.run(Config(), False, True, False, loop=True)
    assert wait.call_count == 2
    state = State(tmp_path / "paper_gate_demo.sqlite", Config())
    assert state.db.execute("SELECT count(*) FROM equity").fetchone() == (1,)
    state.db.close()


def test_summary_once(ledger):
    runner.cycle(ledger, False, True, "demo")
    runner.cycle(ledger, False, True, "demo")
    assert ledger.db.execute(
        "SELECT count(*) FROM outbox WHERE message LIKE 'الملخص%'"
    ).fetchone() == (1,)


def test_chat_ids_private_only(bot, monkeypatch, capsys):
    from tradebot.notify import chat_ids

    monkeypatch.setattr("tradebot.config.load", lambda: Config())
    response = Mock()
    response.json.return_value = {
        "ok": True,
        "result": [
            {"message": {"chat": {"type": "private", "id": 12}, "text": "hidden"}},
            {"message": {"chat": {"type": "group", "id": 34}}},
        ],
    }
    monkeypatch.setattr(requests, "post", Mock(return_value=response))
    chat_ids()
    assert capsys.readouterr().out.strip() == "[12]"
