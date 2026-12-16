import contextlib
import json
import os
import pytest
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.account import deactivate_account, export_user, purge_account, purge_due_accounts, purge_old_messages, reactivate_account
from core.db import _connect, create_user, create_user_with_channel, deactivate_fact, deactivate_message, get_messages, get_user, init_db, save_fact, save_message, update_user_profile
from core import account, db as core_db


@pytest.mark.parametrize("name, expected", [
    ("Ana Maria", "user-{id}-Ana-Maria.json"),
    ("Ana/Maria", "user-{id}-AnaMaria.json"),
    ("🙂", "user-{id}.json"),
])
def test_export_file_name_is_safe_and_led_by_the_id(name, expected):
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user_with_channel(db_path, name, "cli", "key-1")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = export_user(db_path, user_id)

        assert os.path.basename(path) == expected.format(id=user_id)
        assert os.path.dirname(path) == exports_dir


def test_export_leaves_the_vectors_out():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user_with_channel(db_path, "Ana", "discord", "key-123")
        fact_id = save_fact(db_path, user_id, "has a dog named Toby")
        core_db.save_fact_vectors(db_path, user_id, "m1", [(fact_id, [0.5, -1.25])])

        with patch("core.account.config.EXPORTS_DIR", os.path.join(tmp, "exports")):
            path = export_user(db_path, user_id)

        with open(path) as export_file:
            text = export_file.read()
        assert set(json.loads(text)) == {"user", "channels", "facts", "instructions", "messages", "fact_links", "scheduled_tasks"}
        assert "vector" not in text


def test_export_writes_every_record_without_channel_keys():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user_with_channel(db_path, "Ana", "discord", "key-123", language="es")
        retired_id = save_fact(db_path, user_id, "likes tea")
        deactivate_fact(db_path, user_id, retired_id)
        save_fact(db_path, user_id, "lives in Panama")
        undone_id = save_message(db_path, user_id, "assistant", "a reply never read")
        deactivate_message(db_path, user_id, undone_id)
        save_message(db_path, user_id, "user", "hola")
        core_db.add_scheduled_task(db_path, user_id, "call the bank", "discord", "key-123", "2030-01-02", "09:00", "2030-01-02 14:00:00", max_active=50)
        core_db.add_scheduled_task(db_path, user_id, "drink water", "discord", "key-123", "2030-01-02", "09:00", "2030-01-02 14:00:00", max_active=50, days="mon", every_minutes=45, window_start="09:00", window_end="19:30")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = export_user(db_path, user_id)

        with open(path) as export_file:
            exported = json.load(export_file)

        assert [t["channel"] for t in exported["scheduled_tasks"]] == ["discord", "discord"]
        assert [(t["every_minutes"], t["window_start"], t["window_end"]) for t in exported["scheduled_tasks"]] == [(None, None, None), (45, "09:00", "19:30")]
        assert "key" not in exported["scheduled_tasks"][0]
        assert exported["user"]["name"] == "Ana"
        assert {fact["content"] for fact in exported["facts"]} == {"likes tea", "lives in Panama"}
        assert {message["content"] for message in exported["messages"]} == {"a reply never read", "hola"}
        assert exported["channels"] == ["discord"]
        assert "key-123" not in json.dumps(exported)
        assert oct(os.stat(path).st_mode)[-3:] == "600"


def test_deactivate_account_writes_an_export_and_marks_deactivated():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = deactivate_account(db_path, user_id)

        assert os.path.exists(path)
        assert get_user(db_path, user_id)["deactivated_at"] is not None


def test_deactivate_account_leaves_the_account_active_when_export_fails():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.export_user", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                deactivate_account(db_path, user_id)

        assert get_user(db_path, user_id)["deactivated_at"] is None


def test_reactivate_account_clears_the_mark_and_destroys_the_export():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = deactivate_account(db_path, user_id)
            removed = reactivate_account(db_path, user_id)

        assert removed == [path]
        assert not os.path.exists(path)
        assert get_user(db_path, user_id)["deactivated_at"] is None


def test_reactivate_account_finds_the_export_after_a_profile_rename():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = deactivate_account(db_path, user_id)
            update_user_profile(db_path, user_id, name="Raul")
            reactivate_account(db_path, user_id)

        assert not os.path.exists(path)


def test_reactivate_account_restores_even_when_the_export_is_already_gone():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            os.remove(deactivate_account(db_path, user_id))
            removed = reactivate_account(db_path, user_id)

        assert removed == []
        assert get_user(db_path, user_id)["deactivated_at"] is None


def test_reactivate_account_keeps_the_account_deactivated_when_the_export_cannot_be_destroyed():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            deactivate_account(db_path, user_id)
            with patch("core.account.os.remove", side_effect=OSError("read-only file system")):
                with pytest.raises(OSError):
                    reactivate_account(db_path, user_id)

        assert get_user(db_path, user_id)["deactivated_at"] is not None


def test_purge_due_accounts_erases_an_expired_account_and_its_export():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = deactivate_account(db_path, user_id)
            purged = purge_due_accounts(db_path, now=datetime(2100, 1, 1, tzinfo=timezone.utc))

        assert purged == [user_id]
        assert get_user(db_path, user_id) is None
        assert not os.path.exists(path)


def test_guard_purging_an_account_erases_its_interval_task():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user_with_channel(db_path, "Lena", "discord", "key-1")
        core_db.add_scheduled_task(db_path, user_id, "drink water", "discord", "key-1", "2030-01-02", "09:00", "2030-01-02 14:00:00", max_active=50, days="mon", every_minutes=45, window_start="09:00", window_end="19:30")

        with patch("core.account.config.EXPORTS_DIR", os.path.join(tmp, "exports")):
            deactivate_account(db_path, user_id)
            purge_due_accounts(db_path, now=datetime(2100, 1, 1, tzinfo=timezone.utc))

        with contextlib.closing(_connect(db_path)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM scheduled_tasks WHERE user_id=?", (user_id,)).fetchone()[0] == 0


def test_purge_due_accounts_leaves_the_still_deactivated_and_the_active_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        staying = create_user(db_path, "Ana", "es")
        leaving = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            path = deactivate_account(db_path, leaving)
            purged = purge_due_accounts(db_path)

        assert purged == []
        assert get_user(db_path, leaving) is not None
        assert get_user(db_path, staying) is not None
        assert os.path.exists(path)


def test_purge_account_refuses_an_account_that_was_never_deactivated():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with pytest.raises(ValueError):
            purge_account(db_path, user_id)

        assert get_user(db_path, user_id) is not None


def test_purge_account_respects_the_window_unless_it_is_explicitly_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        exports_dir = os.path.join(tmp, "exports")
        init_db(db_path)
        user_id = create_user(db_path, "Lena", "es")

        with patch("core.account.config.EXPORTS_DIR", exports_dir):
            deactivate_account(db_path, user_id)
            with pytest.raises(ValueError):
                purge_account(db_path, user_id)
            assert get_user(db_path, user_id) is not None

            purge_account(db_path, user_id, ignore_deadline=True)

        assert get_user(db_path, user_id) is None


NOW = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)


@contextlib.contextmanager
def _database_with_messages(ages_in_days):
    """Open a throwaway database holding one message per age given, and yield its path."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, name="Lena")
        for age in ages_in_days:
            message_id = save_message(db_path, user_id, "user", f"hace {age} dias")
            stamp = (NOW - timedelta(days=age)).strftime("%Y-%m-%d %H:%M:%S")
            with contextlib.closing(_connect(db_path)) as conn:
                conn.execute("UPDATE messages SET created_at=? WHERE id=?", (stamp, message_id))
                conn.commit()
        yield db_path, user_id


def test_erases_conversation_past_the_retention_window():
    with patch("config.MESSAGE_RETENTION_DAYS", 30):
        with _database_with_messages([40, 5]) as (db_path, user_id):
            purge_old_messages(db_path, now=NOW)

            kept = [message["content"] for message in get_messages(db_path, user_id)]
            assert kept == ["hace 5 dias"]


def test_reports_how_many_messages_it_erased():
    with patch("config.MESSAGE_RETENTION_DAYS", 30):
        with _database_with_messages([40, 40, 5]) as (db_path, _):
            assert purge_old_messages(db_path, now=NOW) == 2


def test_the_retention_window_comes_from_the_setting():
    # The same message survives a 30-day window and does not survive a 3-day one.
    with patch("config.MESSAGE_RETENTION_DAYS", 30):
        with _database_with_messages([10]) as (db_path, _):
            assert purge_old_messages(db_path, now=NOW) == 0
    with patch("config.MESSAGE_RETENTION_DAYS", 3):
        with _database_with_messages([10]) as (db_path, _):
            assert purge_old_messages(db_path, now=NOW) == 1


def test_reads_the_clock_when_no_moment_is_given():
    with patch("config.MESSAGE_RETENTION_DAYS", 30):
        with _database_with_messages([40]) as (db_path, _):
            assert purge_old_messages(db_path) == 1


@pytest.mark.parametrize("text", ["llamar al banco", "call the bank"])
def test_purge_done_tasks_erases_tasks_done_past_the_window_and_no_active_one(text):
    stamp = lambda days: (NOW - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    with patch("config.MESSAGE_RETENTION_DAYS", 30), tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user_with_channel(db_path, "Lena", "discord", "42")
        ids = [core_db.add_scheduled_task(db_path, user_id, f"{text} {n}", "discord", "42", "2026-07-01", "09:00", stamp(40), max_active=50)[0] for n in range(5)]
        with contextlib.closing(_connect(db_path)) as conn:
            for task_id, age in zip(ids[:4], (40, 40, 30, 5)):
                conn.execute("UPDATE scheduled_tasks SET state='done', done_at=? WHERE id=?", (stamp(age), task_id))
            conn.execute("UPDATE scheduled_tasks SET created_at=? WHERE id=?", (stamp(40), ids[4]))
            conn.commit()

        assert account.purge_done_tasks(db_path, now=NOW) == 2

        with contextlib.closing(_connect(db_path)) as conn:
            assert [row[0] for row in conn.execute("SELECT id FROM scheduled_tasks ORDER BY id")] == ids[2:]
