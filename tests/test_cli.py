import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import contextlib
import logging
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

import config
from channels import cli
from channels.cli import get_client_key
from core.db import _connect, add_scheduled_task, create_user_with_channel, get_messages, init_db
import core.schedule as core_schedule
from core.schedule import count_refusal
from core.session import Session
from core.strings import msg
from tests.test_schedule import OTHER_TEXTS, rows_of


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
    db, _, _, sessions = cli_person(tmp_path, language, "2099-01-07", "2099-01-07 14:00:00")

    class LaterClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2099, 1, 7, 14, 0, 20, tzinfo=timezone.utc)

    with patch("channels.cli.datetime", LaterClock):
        cli.deliver_due(db, sessions, KEY)

    assert capsys.readouterr().out == TEXTS[(language, False)] + "\n"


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


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("case", ["claim", "text"])
def test_a_delivery_pass_that_fails_never_leaves_deliver_due_and_the_other_tasks_still_arrive(tmp_path, capsys, caplog, language, case):
    db, user_id, task_id, sessions = cli_person(tmp_path, language)
    other_id = add_scheduled_task(db, user_id, OTHER_TEXTS[language], "cli", KEY, "2026-12-16", "08:59", "2026-12-16 13:59:00", max_active=50)[0]
    now = datetime(2026, 12, 16, 14, 0, 20, tzinfo=timezone.utc)
    real = cli.reminder_text

    def fail_for_the_first(task, when):
        if task["id"] == task_id:
            raise ValueError("cannot build")
        return real(task, when)

    target, effect = ("claim_due", sqlite3.OperationalError("database is locked")) if case == "claim" else ("reminder_text", fail_for_the_first)
    with patch(f"channels.cli.{target}", side_effect=effect), caplog.at_level(logging.INFO):
        cli.deliver_due(db, sessions, KEY, now)

    first = next(row for row in rows_of(db) if row["id"] == task_id)
    assert (first["state"], first["claimed_at"], first["attempts"]) == ("active", None, int(case == "text"))
    assert not any(text[language] in m for text in (CALL, OTHER_TEXTS) for m in caplog.messages)
    if case == "claim":
        assert capsys.readouterr().out == ""
        assert [(r.name, r.levelno, r.getMessage()) for r in caplog.records if r.levelno >= logging.ERROR] == [("channels.cli", logging.ERROR, "delivery pass failed")]
        return
    text = msg("task_reminder", language, text=OTHER_TEXTS[language])
    assert capsys.readouterr().out == text + "\n"
    assert get_messages(db, user_id)[-1]["content"] == text and sessions[("cli", KEY)].conversation_history[-1]["content"] == text
    assert f"schedule: user {user_id} — task {task_id} not shown, ValueError; refusal 1 of 10, released" in caplog.messages


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("before, after, state, status", [
    (8, 9, "active", "refusal 9 of 10, released"),
    (9, 10, "done", "dropped after 10 refusals"),
    (0, 0, "active", "release failed, claim kept"),
])
def test_a_reminder_text_that_cannot_be_built_is_counted_like_a_refusal(tmp_path, capsys, caplog, language, before, after, state, status):
    db, user_id, task_id, sessions = cli_person(tmp_path, language)
    with contextlib.closing(_connect(db)) as conn, conn:
        conn.execute("UPDATE scheduled_tasks SET attempts=? WHERE id=?", (before, task_id))
    counting = sqlite3.OperationalError("locked") if status.startswith("release failed") else None
    with patch("channels.cli.reminder_text", side_effect=ValueError("cannot build")), \
            patch("channels.cli.count_refusal", create=True, side_effect=counting or count_refusal):
        cli.deliver_due(db, sessions, KEY, datetime(2026, 12, 16, 14, 0, 20, tzinfo=timezone.utc))

    row = next(row for row in rows_of(db) if row["id"] == task_id)
    assert (row["attempts"], row["state"], row["claimed_at"] is None, row["done_at"]) == (
        after, state, counting is None, "2026-12-16 14:00:20" if state == "done" else None)
    assert f"schedule: user {user_id} — task {task_id} not shown, ValueError; {status}" in caplog.messages
    assert capsys.readouterr().out == "" and get_messages(db, user_id) == [] and CALL[language] not in caplog.text


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_reminder_sent_while_the_database_refuses_its_record_is_sent_once_in_twenty_minutes(tmp_path, capsys, caplog, language):
    db, user_id, a_id, sessions = cli_person(tmp_path, language)
    b_id = add_scheduled_task(db, user_id, OTHER_TEXTS[language], "cli", KEY, "2026-12-16", "09:10", "2026-12-16 14:10:00", max_active=50)[0]
    real, kept_line = core_schedule.finish_task, f"schedule: user {user_id} — task {a_id} sent, not recorded, OperationalError; claim kept, retried next pass"
    start = datetime(2026, 12, 16, 14, 0, 20, tzinfo=timezone.utc)

    def refuse_a(db_path, task_id, *args, **kwargs):
        if task_id == a_id:
            raise sqlite3.OperationalError("database is locked")
        return real(db_path, task_id, *args, **kwargs)

    caplog.set_level(logging.WARNING)
    with patch("core.schedule.finish_task", refuse_a):
        for n in range(41):
            cli.deliver_due(db, sessions, KEY, start + timedelta(seconds=30 * n))
    a_text, b_text = (msg("task_reminder", language, text=text) for text in (CALL[language], OTHER_TEXTS[language]))
    assert capsys.readouterr().out == f"{a_text}\n{b_text}\n"
    assert [m for m in caplog.messages if "not recorded" in m] == [kept_line] * 41
    assert (rows_of(db)[0]["state"], rows_of(db)[1]["state"]) == ("active", "done")

    cli.deliver_due(db, sessions, KEY, start + timedelta(minutes=20, seconds=30))
    assert (rows_of(db)[0]["state"], capsys.readouterr().out) == ("done", "")
    assert sorted(m["content"] for m in get_messages(db, user_id)) == sorted([a_text, b_text])
    assert len([m for m in caplog.messages if "not recorded" in m]) == 41


if __name__ == "__main__":
    unittest.main()
