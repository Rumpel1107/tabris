import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import contextlib
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

import config
from channels import cli
from channels.cli import get_client_key
from core.db import _connect, add_scheduled_task, create_user_with_channel, get_messages, init_db
from core.session import Session
from core.strings import msg


class TestGetClientKey(unittest.TestCase):

    def test_generates_and_persists_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, ".tabris_client_id")
            key = get_client_key(path)
            self.assertTrue(key)
            self.assertTrue(os.path.exists(path))
            with open(path) as f:
                self.assertEqual(f.read().strip(), key)

    def test_returns_same_key_on_second_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, ".tabris_client_id")
            first = get_client_key(path)
            second = get_client_key(path)
            self.assertEqual(first, second)

    def test_creates_the_identity_file_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, ".tabris_client_id")
            get_client_key(path)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)


CALL = {"es": "llamar al banco", "en": "call the bank"}
KEY = "cli-key-1"


def cli_person(tmp_path, language, due_date="2026-12-16", due_at="2026-12-16 14:00:00"):
    db = str(tmp_path / "test.db")
    init_db(db)
    user_id = create_user_with_channel(db, "Lena", "cli", KEY, language=language, timezone="America/Lima")
    task_id = add_scheduled_task(db, user_id, CALL[language], "cli", KEY, due_date, "09:00", due_at, max_active=50)[0]
    sessions = {("cli", KEY): Session(user_id=user_id, language=language, channel="cli", key=KEY,
                                      conversation_history=[{"role": "user", "content": "hi"}])}
    return db, user_id, task_id, sessions


def cli_task_state(db, task_id):
    with contextlib.closing(_connect(db)) as conn:
        return conn.execute("SELECT state FROM scheduled_tasks WHERE id=?", (task_id,)).fetchone()["state"]


TEXTS = {
    ("es", False): "⏰ Recordatorio: llamar al banco",
    ("en", False): "⏰ Reminder: call the bank",
    ("es", True): "⏰ Recordatorio (era para el miércoles a las 09:00; estuve fuera de servicio): llamar al banco",
    ("en", True): "⏰ Reminder (due Wednesday at 09:00; I was offline): call the bank",
}


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("late", [False, True])
def test_a_due_reminder_is_printed_recorded_and_joins_the_conversation_on_time_or_late(
    tmp_path, capsys, language, late
):
    db, user_id, task_id, sessions = cli_person(tmp_path, language)
    now = datetime(2026, 12, 16, 16 if late else 14, 0, 0 if late else 20, tzinfo=timezone.utc)
    text = TEXTS[(language, late)]

    cli.deliver_due(db, sessions, KEY, now)

    assert capsys.readouterr().out == text + "\n"
    last = get_messages(db, user_id)[-1]
    assert cli_task_state(db, task_id) == "done" and last["content"] == text
    assert sessions[("cli", KEY)].conversation_history[-1] == {"role": "assistant", "content": text, "id": last["id"]}

    cli.deliver_due(db, sessions, KEY, now.replace(minute=1))
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_due_reminder_is_found_with_the_clock_read_inside_the_call(tmp_path, capsys, language):
    db, _, _, sessions = cli_person(tmp_path, language, "2025-12-17", "2025-12-17 14:00:00")

    cli.deliver_due(db, sessions, KEY)

    assert capsys.readouterr().out == TEXTS[(language, True)] + "\n"


@pytest.mark.parametrize("language", ["es", "en"])
def test_chat_delivers_before_every_prompt_the_first_included(tmp_path, language):
    db, user_id, _, _ = cli_person(tmp_path, language)
    events, calls = [], []
    typed = iter(["", "hola" if language == "es" else "hello", msg("exit_command", language)])

    def fake_input(prompt=""):
        events.append("prompt")
        return next(typed)

    def fake_deliver(*args, **kwargs):
        events.append("deliver")
        calls.append((args, kwargs))

    with patch.object(config, "DB_PATH", db), patch("channels.cli.get_client_key", return_value=KEY), \
            patch("channels.cli.deliver_due", fake_deliver), patch("builtins.input", fake_input), \
            patch("channels.cli.route_message", lambda text: "exit" if text == msg("exit_command", language) else "general"), \
            patch("channels.cli.safe_handle_turn", return_value="ok"):
        cli.chat()

    assert events == ["deliver", "prompt"] * 3
    assert all(kwargs == {} and len(args) == 3 for args, kwargs in calls)
    assert all(args[0] == db and args[2] == KEY for args, _ in calls)
    held = calls[0][0][1]
    assert all(args[1] is held for args, _ in calls) and held[("cli", KEY)].user_id == user_id


if __name__ == "__main__":
    unittest.main()
