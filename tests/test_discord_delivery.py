import asyncio
import logging
import sqlite3
import threading
from unittest.mock import patch

import pytest

from channels import discord_ch
from core import schedule
from core.db import add_scheduled_task, create_user_with_channel, get_messages
from core.schedule import kept_unrecorded, record_delivery
from core.strings import msg
from tests.test_discord_ch import CALL, PAY, at, dm, new_person, new_task, run_pass, task_row  # noqa: F401


def test_a_reminder_sent_but_not_recorded_is_recorded_on_a_later_pass_and_never_sent_again(tmp_path, dm, caplog):
    db, user_id = new_person(tmp_path, "en")
    a_id = new_task(db, user_id, CALL["en"])
    b_id = new_task(db, user_id, "pay the power bill", due="2026-12-16 14:00:40")
    texts = [msg("task_reminder", "en", text=text) for text in (CALL["en"], "pay the power bill")]
    attempts = []
    caplog.set_level(logging.WARNING)

    def flaky(db_path, sessions, task, *rest):
        attempts.append(task["id"])
        if task["id"] == a_id and attempts.count(a_id) <= 2:
            raise sqlite3.OperationalError("database is locked")
        return record_delivery(db_path, sessions, task, *rest)

    with patch.object(discord_ch, "record_delivery", flaky):
        asyncio.run(run_pass(db, {}, at(seconds=20)))
        row = task_row(db, a_id)
        assert dm.sent == [(42, texts[0])] and row["state"] == "active" and row["claimed_at"] is not None
        assert "sent, not recorded" in caplog.text and "claim kept" in caplog.text and CALL["en"] not in caplog.text

        asyncio.run(run_pass(db, {}, at(seconds=50)))
        assert (task_row(db, a_id)["state"], task_row(db, b_id)["state"]) == ("active", "done")

        asyncio.run(run_pass(db, {}, at(1, 20)))
        assert task_row(db, a_id)["state"] == "done"
        assert [m["content"] for m in get_messages(db, user_id)].count(texts[0]) == 1

        asyncio.run(run_pass(db, {}, at(5, 31)))
    assert dm.sent == [(42, texts[0]), (42, texts[1])]


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_kept_record_waiting_on_one_users_turn_never_holds_the_pass_and_lands_once_the_turn_ends(tmp_path, dm, language):
    db, lena = new_person(tmp_path, language)
    mia = create_user_with_channel(db, "Mia", "discord", "43", language=language, timezone="America/Lima")
    lena_task = new_task(db, lena, CALL[language])
    mia_task = new_task(db, mia, PAY[language], due="2026-12-16 14:00:40", key="43")
    lena_text, mia_text = (msg("task_reminder", language, text=text[language]) for text in (CALL, PAY))

    def locked_for_lena(db_path, sessions, task, *rest):
        if task["id"] == lena_task:
            raise sqlite3.OperationalError("database is locked")
        return record_delivery(db_path, sessions, task, *rest)

    with patch.object(discord_ch, "record_delivery", locked_for_lena):
        asyncio.run(run_pass(db, {}, at(seconds=20)))
    assert dm.sent == [(42, lena_text)] and task_row(db, lena_task)["state"] == "active"

    async def scenario():
        lock = asyncio.Lock()
        await lock.acquire()
        discord_ch._locks["42"] = lock
        returned = await asyncio.wait_for(discord_ch.delivery_pass(db, {}, at(seconds=50)), 5)
        assert len(returned) == 2
        await asyncio.wait_for(returned[1], 5)
        assert (43, mia_text) in dm.sent
        assert (task_row(db, mia_task)["state"], task_row(db, lena_task)["state"]) == ("done", "active")
        lock.release()
        await asyncio.gather(*returned)
        assert task_row(db, lena_task)["state"] == "done" and kept_unrecorded("discord") == []
        assert [m["content"] for m in get_messages(db, lena)].count(lena_text) == 1
        await run_pass(db, {}, at(1, 20))

    asyncio.run(scenario())
    assert [m["content"] for m in get_messages(db, lena)].count(lena_text) == 1
    assert [text for _, text in dm.sent].count(lena_text) == 1


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_kept_send_recorded_while_a_later_pass_claims_is_never_sent_again(tmp_path, dm, language):
    db, user_id = new_person(tmp_path, language)
    task_id = add_scheduled_task(
        db, user_id, CALL[language], "discord", "42", "2026-12-16", "09:00", "2026-12-16 14:00:00", max_active=50,
        days="mon,tue,wed,thu,fri,sat,sun", every_minutes=45, window_start="09:00", window_end="20:00",
    )[0]
    text = msg("task_reminder", language, text=CALL[language])
    claimed, forgotten = threading.Event(), threading.Event()
    real_claim, real_forget = schedule.claim_due_tasks, discord_ch.forget_unrecorded

    def locked(*args):
        raise sqlite3.OperationalError("database is locked")

    def claim_then_wait(*args, **kwargs):
        result = real_claim(*args, **kwargs)
        claimed.set()
        assert forgotten.wait(5)
        return result

    def record_after_claim(*args):
        assert claimed.wait(5)
        return record_delivery(*args)

    def forget_then_signal(task_id):
        real_forget(task_id)
        forgotten.set()

    with patch.object(discord_ch, "record_delivery", locked):
        asyncio.run(run_pass(db, {}, at(seconds=20)))
    with patch.object(schedule, "claim_due_tasks", claim_then_wait), \
            patch.object(discord_ch, "record_delivery", record_after_claim), \
            patch.object(discord_ch, "forget_unrecorded", forget_then_signal):
        asyncio.run(run_pass(db, {}, at(5, 31)))
    row = task_row(db, task_id)
    assert claimed.is_set() and forgotten.is_set()
    assert dm.sent == [(42, text)]
    assert (row["occurrences"], row["local_time"], row["due_at"], row["claimed_at"], row["state"]) == (
        1, "09:45", "2026-12-16 14:45:00", None, "active")
    assert [m["content"] for m in get_messages(db, user_id)].count(text) == 1
    assert kept_unrecorded("discord") == []
