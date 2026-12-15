import config
import contextlib
import os
import pytest
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.db import create_link_code, create_user, create_user_with_channel, deactivate_user, delete_user_completely, find_link_code, find_user_by_key, get_deactivated_users, get_user, init_db, reactivate_user, redeem_link_code, register_user_channel, save_fact, save_instruction, save_message, _connect
from core import db as core_db


class TestUserChannels(unittest.TestCase):

    def test_find_returns_none_when_key_not_registered(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            self.assertIsNone(find_user_by_key(db, "cli", "abc-123"))

    def test_register_then_find_returns_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            user_id = create_user(db, "Lena", "es")
            register_user_channel(db, user_id, "cli", "abc-123")
            user = find_user_by_key(db, "cli", "abc-123")
            self.assertEqual(user["id"], user_id)
            self.assertEqual(user["language"], "es")

    def test_create_user_with_channel_links_it_in_one_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            user_id = create_user_with_channel(db, "Lena", "discord", "42", language="es")
            user = find_user_by_key(db, "discord", "42")
            self.assertEqual(user["id"], user_id)
            self.assertEqual(user["language"], "es")

    def test_create_user_with_channel_leaves_no_user_when_the_channel_is_taken(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            create_user_with_channel(db, "Ana", "discord", "42")

            with self.assertRaises(sqlite3.IntegrityError):
                create_user_with_channel(db, "Lena", "discord", "42")

            with contextlib.closing(_connect(db)) as conn:
                names = [row[0] for row in conn.execute("SELECT name FROM users")]
            self.assertEqual(names, ["Ana"])

    def test_same_key_different_channel_is_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            user_id = create_user(db, "Lena", "es")
            register_user_channel(db, user_id, "cli", "shared-key")
            self.assertIsNone(find_user_by_key(db, "telegram", "shared-key"))

    def test_duplicate_channel_key_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            id1 = create_user(db, "Lena", "es")
            id2 = create_user(db, "Ana", "en")
            register_user_channel(db, id1, "cli", "dup-key")
            with self.assertRaises(sqlite3.IntegrityError):
                register_user_channel(db, id2, "cli", "dup-key")

def test_create_link_code_returns_unique_codes(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")

    code1 = create_link_code(db_path, user_id)
    code2 = create_link_code(db_path, user_id)

    assert isinstance(code1, str) and code1
    assert code1 != code2


@pytest.mark.parametrize("text, expected", [
    ("A2CD4FGH", "A2CD4FGH"),
    ("  a2cd4fgh  ", "A2CD4FGH"),
    ("Tengo este codigo A2CD4FGH", "A2CD4FGH"),
    ("mi codigo es a2cd4fgh, gracias", "A2CD4FGH"),
    ("Me llamo Carlos", None),
    ("MARGARET", None),
    ("A2CD4FG", None),
    ("A2CD4FGHJ", None),
    ("A2CD4F$H", None),
    ("A2CD4FG0", None),
    ("", None),
])
def test_find_link_code(text, expected):
    assert find_link_code(text) == expected


def test_find_link_code_accepts_what_create_link_code_produces(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")

    code = create_link_code(db_path, user_id)

    assert find_link_code(code) == code


def test_create_link_code_always_contains_a_digit(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")

    codes = [create_link_code(db_path, user_id) for _ in range(50)]

    assert all(any(char.isdigit() for char in code) for code in codes)


def test_create_link_code_invalidates_previous_unused_codes(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")

    old_code = create_link_code(db_path, user_id)
    new_code = create_link_code(db_path, user_id)

    assert redeem_link_code(db_path, old_code, "discord", "disc-key-1") is None
    assert redeem_link_code(db_path, new_code, "discord", "disc-key-2") == user_id


def test_create_link_code_leaves_other_users_codes_active(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    other_id = create_user(db_path, "Ana", "en")
    other_code = create_link_code(db_path, other_id)

    create_link_code(db_path, user_id)

    assert redeem_link_code(db_path, other_code, "discord", "disc-key-1") == other_id


def test_redeem_link_code_links_new_channel(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    code = create_link_code(db_path, user_id)

    result = redeem_link_code(db_path, code, "discord", "disc-key-1")
    linked = find_user_by_key(db_path, "discord", "disc-key-1")

    assert result == user_id
    assert linked is not None and linked["id"] == user_id


def test_deactivate_user_sets_deactivated_at(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")

    deactivate_user(db_path, user_id)

    assert get_user(db_path, user_id)["deactivated_at"] is not None


def test_deactivate_user_expires_active_link_codes(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    code = create_link_code(db_path, user_id)

    deactivate_user(db_path, user_id)

    assert redeem_link_code(db_path, code, "discord", "disc-key-1") is None


def test_reactivate_user_clears_the_deactivation_mark(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    deactivate_user(db_path, user_id)

    reactivate_user(db_path, user_id)

    assert get_user(db_path, user_id)["deactivated_at"] is None


def test_get_deactivated_users_returns_only_those_marked_with_their_date(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    create_user(db_path, "Ana", "es")
    leaving = create_user(db_path, "Lena", "es")
    deactivate_user(db_path, leaving)

    deactivated = get_deactivated_users(db_path)

    assert [row["id"] for row in deactivated] == [leaving]
    assert deactivated[0]["deactivated_at"] is not None


def _rows_of_user(db_path, user_id):
    with contextlib.closing(_connect(db_path)) as conn:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column}=?", (user_id,)).fetchone()[0]
            for table, column in (("users", "id"), ("facts", "user_id"), ("instructions", "user_id"),
                                  ("messages", "user_id"), ("user_channels", "user_id"), ("link_codes", "user_id"),
                                  ("fact_links", "user_id"), ("fact_vectors", "user_id"), ("scheduled_tasks", "user_id"))
        }


def _task(db_path, user_id):
    core_db.add_scheduled_task(db_path, user_id, "call the bank", "discord", "key-1", "2030-01-02", "09:00", "2030-01-02 14:00:00", max_active=50)


def _fact_with_vector(db_path, user_id, content):
    fact_id = save_fact(db_path, user_id, content)
    core_db.save_fact_vectors(db_path, user_id, "m1", [(fact_id, [0.5, -1.25])])
    return fact_id


def test_delete_user_completely_leaves_no_row_in_any_table(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user_with_channel(db_path, "Ana", "discord", "key-1")
    from core.db import retire_fact
    old_id, new_id = save_fact(db_path, user_id, "likes tea"), save_fact(db_path, user_id, "likes coffee")
    save_instruction(db_path, user_id, "answer briefly")
    save_message(db_path, user_id, "user", "hola")
    create_link_code(db_path, user_id)
    retire_fact(db_path, user_id, old_id, [(new_id, "replaced_by", None)])
    core_db.save_fact_vectors(db_path, user_id, "m1", [(new_id, [0.5])])
    assert _rows_of_user(db_path, user_id)["fact_links"] == 1
    assert _rows_of_user(db_path, user_id)["fact_vectors"] == 1
    _task(db_path, user_id)
    assert _rows_of_user(db_path, user_id)["scheduled_tasks"] == 1

    delete_user_completely(db_path, user_id)

    assert set(_rows_of_user(db_path, user_id).values()) == {0}


def test_delete_user_completely_touches_nobody_else(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    leaving = create_user_with_channel(db_path, "Ana", "discord", "key-1")
    staying = create_user_with_channel(db_path, "Lena", "cli", "key-2")
    _fact_with_vector(db_path, leaving, "likes tea")
    _fact_with_vector(db_path, staying, "likes coffee")
    save_message(db_path, staying, "user", "hola")
    _task(db_path, leaving)
    _task(db_path, staying)

    delete_user_completely(db_path, leaving)

    assert _rows_of_user(db_path, staying) == {"users": 1, "facts": 1, "instructions": 0, "messages": 1, "user_channels": 1, "link_codes": 0, "fact_links": 0, "fact_vectors": 1, "scheduled_tasks": 1}


class _ConnectionFailingOnTheUserRow:
    """A real connection that refuses the last statement, standing in for a crash mid-delete."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, *args):
        if sql.strip().upper().startswith("DELETE FROM USERS"):
            raise sqlite3.OperationalError("interrupted halfway")
        return self._conn.execute(sql, *args)

    def commit(self):
        self._conn.commit()

    def __enter__(self):
        return self._conn.__enter__()

    def __exit__(self, *exc_info):
        return self._conn.__exit__(*exc_info)

    def close(self):
        self._conn.close()


def test_delete_user_completely_is_all_or_nothing(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user_with_channel(db_path, "Ana", "discord", "key-1")
    _fact_with_vector(db_path, user_id, "likes tea")
    _task(db_path, user_id)

    with patch("core.db._connect", lambda path: _ConnectionFailingOnTheUserRow(_connect(path))):
        with pytest.raises(sqlite3.OperationalError):
            delete_user_completely(db_path, user_id)

    assert _rows_of_user(db_path, user_id) == {"users": 1, "facts": 1, "instructions": 0, "messages": 0, "user_channels": 1, "link_codes": 0, "fact_links": 0, "fact_vectors": 1, "scheduled_tasks": 1}


def test_an_account_erased_by_the_code_of_an_earlier_tag_takes_its_instructions_with_it(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user_with_channel(db_path, "Ana", "discord", "key-1")
    save_instruction(db_path, user_id, "answer briefly")

    # what delete_user_completely ran before item 35q, after a rollback against this same database
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            for table in ("link_codes", "user_channels", "messages", "facts"):
                conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM users WHERE id=?", (user_id,))

    assert set(_rows_of_user(db_path, user_id).values()) == {0}


def test_an_account_erased_by_the_code_of_an_earlier_tag_takes_its_vectors_with_it(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    erased = create_user_with_channel(db_path, "Ana", "discord", "key-1")
    staying = create_user_with_channel(db_path, "Lena", "cli", "key-2")
    _fact_with_vector(db_path, erased, "likes tea")
    _fact_with_vector(db_path, staying, "likes coffee")

    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            for table in ("link_codes", "user_channels", "messages", "fact_links", "facts", "instructions"):
                conn.execute(f"DELETE FROM {table} WHERE user_id=?", (erased,))
            conn.execute("DELETE FROM users WHERE id=?", (erased,))

    assert set(_rows_of_user(db_path, erased).values()) == {0}
    assert _rows_of_user(db_path, staying)["fact_vectors"] == 1


def test_an_account_erased_by_the_code_of_an_earlier_tag_takes_its_tasks_with_it(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    erased = create_user_with_channel(db_path, "Ana", "discord", "key-1")
    staying = create_user_with_channel(db_path, "Lena", "cli", "key-2")
    _task(db_path, erased)
    _task(db_path, staying)

    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            conn.execute("DELETE FROM user_channels WHERE user_id=?", (erased,))
            conn.execute("DELETE FROM users WHERE id=?", (erased,))

    assert set(_rows_of_user(db_path, erased).values()) == {0}
    assert _rows_of_user(db_path, staying)["scheduled_tasks"] == 1


def test_redeem_rejects_deactivated_account_even_with_a_valid_code(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    with contextlib.closing(_connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO link_codes (code, user_id, expires_at) VALUES (?, ?, datetime('now', '+5 minutes'))",
            ("TESTCOD3", user_id),
        )
        conn.execute("UPDATE users SET deactivated_at = datetime('now') WHERE id=?", (user_id,))
        conn.commit()

    result = redeem_link_code(db_path, "TESTCOD3", "discord", "disc-key-1")

    assert result is None


def test_redeem_rejects_expired_code(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    monkeypatch.setattr(config, "LINK_CODE_TTL_SECONDS", -60)   # code is born already expired
    code = create_link_code(db_path, user_id)

    result = redeem_link_code(db_path, code, "discord", "disc-key-1")

    assert result is None
    assert find_user_by_key(db_path, "discord", "disc-key-1") is None


def test_redeem_code_is_single_use(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    code = create_link_code(db_path, user_id)

    first = redeem_link_code(db_path, code, "discord", "disc-key-1")
    second = redeem_link_code(db_path, code, "telegram", "tg-key-1")

    assert first == user_id
    assert second is None
    assert find_user_by_key(db_path, "telegram", "tg-key-1") is None


class TestNonUniqueNames(unittest.TestCase):

    def test_two_users_can_share_a_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            id1 = create_user(db, "Oscar", "es")
            id2 = create_user(db, "Oscar", "en")
            self.assertNotEqual(id1, id2)
