import config
import contextlib
import logging
import os
import pytest
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.db import deactivate_fact, deactivate_message, create_user, create_user_with_channel, delete_messages_before, get_facts, get_instructions, get_last_message_time, get_messages, get_user, get_user_channels, get_user_records, init_db, register_user_channel, retire_instruction, save_fact, save_instruction, save_message, update_user_profile, _connect
from core import db as core_db


class TestInitDb(unittest.TestCase):
    
    def test_creates_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            conn.close()
            tables = {row[0] for row in rows}
            self.assertIn("users", tables)
            self.assertIn("facts", tables)
            self.assertIn("messages", tables)
    
    def test_facts_has_is_active_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            cols = [row[1] for row in conn.execute("PRAGMA table_info(facts)").fetchall()]
            conn.close()
            self.assertIn("is_active", cols)
    
    def test_messages_has_is_active_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            cols = [row[1] for row in conn.execute("PRAGMA table_info(messages)").fetchall()]
            conn.close()
            self.assertIn("is_active", cols)

    def test_creates_the_data_directory_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = os.path.join(tmp, "data")
            init_db(os.path.join(data_dir, "test.db"))
            self.assertTrue(os.path.isdir(data_dir))
            self.assertEqual(os.stat(data_dir).st_mode & 0o777, 0o700)

    def test_creates_the_database_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            self.assertEqual(os.stat(db_path).st_mode & 0o777, 0o600)

    def test_locks_down_a_data_directory_that_already_existed(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = os.path.join(tmp, "data")
            os.makedirs(data_dir, mode=0o755)
            init_db(os.path.join(data_dir, "test.db"))
            self.assertEqual(os.stat(data_dir).st_mode & 0o777, 0o700)

class TestCreateUser(unittest.TestCase):
    
    def test_creates_user_and_returns_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            
            user_id = create_user(db_path, name="Lena", language="es")
            
            self.assertIsNotNone(user_id)
            self.assertIsInstance(user_id, int)
            
    def test_default_language_is_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            
            user_id = create_user(db_path, name="Ana")
            
            conn = sqlite3.connect(db_path)
            row = conn.execute("SELECT language FROM users WHERE id=?", (user_id,)).fetchone()
            conn.close()
            self.assertEqual(row[0], "en")


def test_create_user_stores_location_and_timezone():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, name="Lena", language="es",
                              location="Panama", timezone="America/Panama")
        user = get_user(db_path, user_id)
        assert user["location"] == "Panama"
        assert user["timezone"] == "America/Panama"


def test_users_has_deactivated_at_column():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        with contextlib.closing(_connect(db_path)) as conn:
            cols = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
        assert "deactivated_at" in cols


def test_init_db_adds_deactivated_at_to_an_older_database():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, name="Ana")
        with contextlib.closing(_connect(db_path)) as conn:
            conn.execute("ALTER TABLE users DROP COLUMN deactivated_at")
            conn.commit()

        init_db(db_path)

        with contextlib.closing(_connect(db_path)) as conn:
            cols = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
        assert "deactivated_at" in cols
        assert get_user(db_path, user_id)["name"] == "Ana"


def test_get_user_records_returns_everything_stored():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user_with_channel(db_path, "Ana", "discord", "key-123")
        from core.db import retire_fact
        retired_id = save_fact(db_path, user_id, "likes tea")
        panama_id = save_fact(db_path, user_id, "lives in Panama")
        said_id = save_message(db_path, user_id, "user", "ya no tomo té")
        retire_fact(db_path, user_id, retired_id, [(panama_id, "replaced_by", said_id)])
        other_id = create_user_with_channel(db_path, "Mara", "discord", "key-456")
        other_old, other_new = save_fact(db_path, other_id, "likes tea"), save_fact(db_path, other_id, "likes coffee")
        retire_fact(db_path, other_id, other_old, [(other_new, "restated_as", None)])
        retired_instruction = save_instruction(db_path, user_id, "answer in English")
        retire_instruction(db_path, user_id, retired_instruction)
        save_instruction(db_path, user_id, "answer briefly")
        undone_id = save_message(db_path, user_id, "assistant", "a reply never read")
        deactivate_message(db_path, user_id, undone_id)
        save_message(db_path, user_id, "user", "hola")

        records = get_user_records(db_path, user_id)

        assert records["user"]["name"] == "Ana"
        assert {fact["content"] for fact in records["facts"]} == {"likes tea", "lives in Panama"}
        assert {row["content"] for row in records["instructions"]} == {"answer in English", "answer briefly"}
        assert {message["content"] for message in records["messages"]} == {"ya no tomo té", "a reply never read", "hola"}
        assert records["channels"] == ["discord"]
        assert [(link["user_id"], link["fact_id"], link["related_fact_id"], link["relation"], link["message_id"])
                for link in records["fact_links"]] == [(user_id, retired_id, panama_id, "replaced_by", said_id)]


def test_create_user_defaults_location_and_timezone():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        init_db(db_path)
        user_id = create_user(db_path, name="Ana")
        user = get_user(db_path, user_id)
        assert user["location"] == ""
        assert user["timezone"] == "UTC"


class TestGetUser(unittest.TestCase):
    
    def test_returns_user_dict(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            user_id = create_user(db_path, name="Lena", language="es")
            
            user = get_user(db_path, user_id)
            
            self.assertEqual(user["name"], "Lena")
            self.assertEqual(user["language"], "es")
    
    def test_returns_none_if_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            init_db(db_path)
            
            user = get_user(db_path, 999)
            
            self.assertIsNone(user)

class TestFacts(unittest.TestCase):
    
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        init_db(self.db_path)
        self.user_id = create_user(self.db_path, name="Lena", language="es")
    
    def tearDown(self):
        self.tmp.cleanup()
    
    def test_save_and_retrieve_fact(self):
        save_fact(self.db_path, self.user_id, "Prefiere respuestas cortas")
        
        facts = get_facts(self.db_path, self.user_id)
        
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["content"], "Prefiere respuestas cortas")
        self.assertEqual(facts[0]["user_id"], self.user_id)
    
    def test_multiple_facts_same_user(self):
        save_fact(self.db_path, self.user_id, "Trabaja en TaxL")
        save_fact(self.db_path, self.user_id, "Es Scrum Master")
        
        facts = get_facts(self.db_path, self.user_id)
        
        self.assertEqual(len(facts), 2)
    
    def test_facts_isolated_by_user(self):
        other_id = create_user(self.db_path, name="Ana")
        save_fact(self.db_path, self.user_id, "Hecho de Lena")
        save_fact(self.db_path, other_id, "Hecho de Ana")
        
        facts = get_facts(self.db_path, self.user_id)
        
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["content"], "Hecho de Lena")
    
    def test_duplicate_active_fact_raises(self):
        save_fact(self.db_path, self.user_id, "Trabaja en TaxL")
        with self.assertRaises(sqlite3.IntegrityError):
            save_fact(self.db_path, self.user_id, "Trabaja en TaxL")

class TestMessages(unittest.TestCase):
    
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        init_db(self.db_path)
        self.user_id = create_user(self.db_path, name="Lena", language="es")
    
    def tearDown(self):
        self.tmp.cleanup()
    
    def test_save_and_retrieve_message(self):
        message_id = save_message(self.db_path, self.user_id, "user", "Hola Tabris")

        messages = get_messages(self.db_path, self.user_id)

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["role"], "user")
        self.assertEqual(messages[0]["content"], "Hola Tabris")
        self.assertEqual(messages[0]["id"], message_id)

    def test_deactivated_message_is_not_returned(self):
        message_id = save_message(self.db_path, self.user_id, "user", "Hola Tabris")

        deactivate_message(self.db_path, self.user_id, message_id)

        self.assertEqual(get_messages(self.db_path, self.user_id), [])

    def _age(self, message_id, stamp):
        with contextlib.closing(_connect(self.db_path)) as conn:
            conn.execute("UPDATE messages SET created_at=? WHERE id=?", (stamp, message_id))
            conn.commit()

    def test_erases_only_what_predates_the_cutoff(self):
        old = save_message(self.db_path, self.user_id, "user", "de hace mucho")
        self._age(old, "2026-01-01 00:00:00")
        save_message(self.db_path, self.user_id, "user", "de ahora")

        delete_messages_before(self.db_path, "2026-06-01 00:00:00")

        remaining = [message["content"] for message in get_messages(self.db_path, self.user_id)]
        self.assertEqual(remaining, ["de ahora"])

    def test_reports_how_many_it_erased(self):
        for _ in range(3):
            self._age(save_message(self.db_path, self.user_id, "user", "vieja"), "2026-01-01 00:00:00")

        self.assertEqual(delete_messages_before(self.db_path, "2026-06-01 00:00:00"), 3)

    def test_erases_a_retired_message_too(self):
        # A turn undone by item 34g stays in the table with is_active=0; its text is still text.
        retired = save_message(self.db_path, self.user_id, "assistant", "nunca entregada")
        deactivate_message(self.db_path, self.user_id, retired)
        self._age(retired, "2026-01-01 00:00:00")

        delete_messages_before(self.db_path, "2026-06-01 00:00:00")

        with contextlib.closing(_connect(self.db_path)) as conn:
            left = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        self.assertEqual(left, 0)

    def test_erases_across_every_user(self):
        other_id = create_user(self.db_path, name="Ana")
        self._age(save_message(self.db_path, self.user_id, "user", "vieja"), "2026-01-01 00:00:00")
        self._age(save_message(self.db_path, other_id, "user", "vieja"), "2026-01-01 00:00:00")

        self.assertEqual(delete_messages_before(self.db_path, "2026-06-01 00:00:00"), 2)

    def test_deactivate_message_ignores_another_users_message(self):
        other_id = create_user(self.db_path, name="Ana")
        message_id = save_message(self.db_path, self.user_id, "user", "Hola Tabris")

        deactivate_message(self.db_path, other_id, message_id)

        self.assertEqual(len(get_messages(self.db_path, self.user_id)), 1)
    
    def test_get_messages_respects_limit(self):
        for i in range(15):
            save_message(self.db_path, self.user_id, "user", f"mensaje {i}")
        
        messages = get_messages(self.db_path, self.user_id, limit=10)
        
        self.assertEqual(len(messages), 10)
    
    def test_get_messages_returns_most_recent(self):
        for i in range(15):
            save_message(self.db_path, self.user_id, "user", f"mensaje {i}")
        
        messages = get_messages(self.db_path, self.user_id, limit=5)
        
        self.assertEqual(messages[-1]["content"], "mensaje 14")
    
    def test_messages_isolated_by_user(self):
        other_id = create_user(self.db_path, name="Ana")
        save_message(self.db_path, self.user_id, "user", "Mensaje de Lena")
        save_message(self.db_path, other_id, "user", "Mensaje de Ana")
        
        messages = get_messages(self.db_path, self.user_id)
        
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["content"], "Mensaje de Lena")

class TestDeactivateFact(unittest.TestCase):
    
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        init_db(self.db_path)
        self.user_id = create_user(self.db_path, name="Lena", language="es")
    
    def tearDown(self):
        self.tmp.cleanup()
    
    def test_deactivated_fact_not_returned_by_get_facts(self):
        save_fact(self.db_path, self.user_id, "Hecho activo")
        fact_id = save_fact(self.db_path, self.user_id, "Hecho a desactivar")
        
        deactivate_fact(self.db_path, self.user_id, fact_id)
        
        facts = get_facts(self.db_path, self.user_id)
        contents = [f["content"] for f in facts]
        self.assertIn("Hecho activo", contents)
        self.assertNotIn("Hecho a desactivar", contents)
    
    def test_deactivate_does_not_delete_from_db(self):
        fact_id = save_fact(self.db_path, self.user_id, "Hecho importante")
        deactivate_fact(self.db_path, self.user_id, fact_id)
        
        conn = sqlite3.connect(self.db_path)
        row = conn.execute("SELECT is_active FROM facts WHERE id=?", (fact_id,)).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], 0)
    
    def test_deactivate_does_not_affect_other_users_fact(self):
        other_user_id = create_user(self.db_path, name="Otro", language="es")
        fact_id = save_fact(self.db_path, other_user_id, "Hecho de otro usuario")
        
        deactivate_fact(self.db_path, self.user_id, fact_id)
        
        facts = get_facts(self.db_path, other_user_id)
        contents = [f["content"] for f in facts]
        self.assertIn("Hecho de otro usuario", contents)

class TestForeignKeyEnforcement(unittest.TestCase):
    
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        init_db(self.db_path)
    
    def tearDown(self):
        self.tmp.cleanup()
    
    def test_save_fact_with_nonexistent_user_raises(self):
        with self.assertRaises(sqlite3.IntegrityError):
            save_fact(self.db_path, 999, "Hecho huérfano")

class TestUpdateUserProfile(unittest.TestCase):
    def test_updates_only_the_given_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            user_id = create_user(db, "Lena", "en", "New York", "America/New_York")
            update_user_profile(db, user_id, name="Oscar")
            user = get_user(db, user_id)
            self.assertEqual(user["name"], "Oscar")
            self.assertEqual(user["language"], "en")
            self.assertEqual(user["location"], "New York")
            self.assertEqual(user["timezone"], "America/New_York")

    def test_updates_several_fields_at_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            user_id = create_user(db, "Lena", "en", "New York", "America/New_York")
            update_user_profile(db, user_id, location="Chicago", timezone="America/Chicago", language="es")
            user = get_user(db, user_id)
            self.assertEqual(user["location"], "Chicago")
            self.assertEqual(user["language"], "es")

    def test_does_not_affect_other_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            id1 = create_user(db, "Lena", "en")
            id2 = create_user(db, "Ana", "en")
            update_user_profile(db, id1, language="es")
            self.assertEqual(get_user(db, id2)["language"], "en")

    def test_no_fields_leaves_the_row_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            init_db(db)
            user_id = create_user(db, "Lena", "en", "New York", "America/New_York")
            update_user_profile(db, user_id)
            self.assertEqual(get_user(db, user_id)["name"], "Lena")

def test_an_instruction_never_takes_the_number_of_a_fact_being_written_at_the_same_time(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Ana", "es")
    holder = sqlite3.connect(db_path, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    fact_id = holder.execute("INSERT INTO facts (user_id, content) VALUES (?, 'likes tea')", (user_id,)).lastrowid
    saved = []
    writer = threading.Thread(target=lambda: saved.append(save_instruction(db_path, user_id, "answer briefly")))

    writer.start()
    time.sleep(0.3)  # the writer reaches the counter while the fact is still uncommitted
    holder.execute("COMMIT")
    holder.close()
    writer.join()

    assert saved == [fact_id + 1]


def test_a_fact_saved_by_unchanged_code_after_an_instruction_takes_a_number_no_instruction_holds(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Ana", "es")
    first_fact = save_fact(db_path, user_id, "likes tea")
    instruction_id = save_instruction(db_path, user_id, "answer briefly")

    # save_fact is what the code of an earlier tag runs, after a rollback, against this same database
    later_fact = save_fact(db_path, user_id, "lives in Panama")

    assert [first_fact, instruction_id, later_fact] == [1, 2, 3]


def test_a_database_that_never_stored_a_fact_still_numbers_its_first_instruction(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Ana", "es")

    instruction_id = save_instruction(db_path, user_id, "answer briefly")
    fact_id = save_fact(db_path, user_id, "likes tea")

    assert [instruction_id, fact_id] == [1, 2]


def test_retire_instruction_touches_only_the_owners_row(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    ana = create_user(db_path, "Ana", "es")
    lena = create_user(db_path, "Lena", "es")
    kept = save_instruction(db_path, ana, "answer briefly")
    gone = save_instruction(db_path, ana, "answer in English")

    retire_instruction(db_path, lena, kept)
    retire_instruction(db_path, ana, gone)

    assert [row["id"] for row in get_instructions(db_path, ana)] == [kept]
    assert get_instructions(db_path, lena) == []


def test_save_instruction_journals_the_count_and_warns_past_the_line(tmp_path, caplog):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Ana", "es")

    with patch.object(config, "INSTRUCTIONS_WARN_AT", 1), caplog.at_level(logging.INFO, logger="core.db"):
        save_instruction(db_path, user_id, "answer briefly")
        save_instruction(db_path, user_id, "answer in English")

    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("INFO", f"instructions: user {user_id} holds 1"),
        ("INFO", f"instructions: user {user_id} holds 2"),
        ("WARNING", f"instructions: user {user_id} holds 2, past the warning line of 1"),
    ]


class _ConnectionFailingOnTheCount:
    """A real connection that refuses the instruction count, standing in for a lock lost mid-save."""

    def __init__(self, conn):
        self.__dict__["_conn"] = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __setattr__(self, name, value):
        setattr(self._conn, name, value)

    def execute(self, sql, *args):
        if sql.strip().upper().startswith("SELECT COUNT(*) FROM INSTRUCTIONS"):
            raise sqlite3.OperationalError("database is locked")
        return self._conn.execute(sql, *args)


def test_save_instruction_keeps_nothing_when_its_count_cannot_be_read(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Ana", "es")

    with patch("core.db._connect", lambda path: _ConnectionFailingOnTheCount(_connect(path))):
        with pytest.raises(sqlite3.OperationalError):
            save_instruction(db_path, user_id, "answer briefly")

    assert get_instructions(db_path, user_id) == []


def test_save_instruction_is_the_only_code_that_writes_an_instruction():
    root = Path(__file__).resolve().parent.parent
    writes = re.compile(r"\b(?:INSERT|REPLACE)\b[^;\"']*\bINTO\s+instructions\b", re.IGNORECASE)
    writers = {
        str(path.relative_to(root)): len(writes.findall(path.read_text()))
        for path in root.rglob("*.py") if not {"tests", "work"} & set(path.relative_to(root).parts)
    }

    assert {path: count for path, count in writers.items() if count} == {"core/db.py": 1}


def test_save_instruction_refuses_a_path_that_is_not_a_database(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        save_instruction(str(tmp_path), 1, "answer briefly")


def test_deactivate_fact_sets_retired_at(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    save_fact(db_path, user_id, "Trabaja en TaxL")
    fact_id = get_facts(db_path, user_id)[0]["id"]

    deactivate_fact(db_path, user_id, fact_id)

    import sqlite3
    conn = sqlite3.connect(db_path)
    retired_at = conn.execute("SELECT retired_at FROM facts WHERE id=?", (fact_id,)).fetchone()[0]
    conn.close()
    assert retired_at is not None


def test_get_facts_orders_by_id_when_timestamps_tie(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    saved_ids = [save_fact(db_path, user_id, f"Hecho {n}") for n in range(12)]

    assert [fact["id"] for fact in get_facts(db_path, user_id)] == saved_ids


def test_get_user_channels_returns_channel_names(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    register_user_channel(db_path, user_id, "cli", "cli-key-1")
    register_user_channel(db_path, user_id, "discord", "disc-key-1")

    assert get_user_channels(db_path, user_id) == ["cli", "discord"]


def test_get_user_channels_excludes_other_users(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    other_id = create_user(db_path, "Ana", "en")
    register_user_channel(db_path, user_id, "cli", "cli-key-1")
    register_user_channel(db_path, other_id, "discord", "disc-key-1")

    assert get_user_channels(db_path, user_id) == ["cli"]


def test_get_last_message_time_returns_the_newest_of_that_user(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    other_id = create_user(db_path, "Ana", "en")
    older = save_message(db_path, user_id, "user", "ayer")
    newer = save_message(db_path, user_id, "assistant", "hoy")
    intruder = save_message(db_path, other_id, "user", "de otra persona")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.executemany(
            "UPDATE messages SET created_at=? WHERE id=?",
            [("2026-01-01 08:00:00", older),
             ("2026-01-02 08:00:00", newer),
             ("2026-01-03 08:00:00", intruder)],
        )
        conn.commit()

    assert get_last_message_time(db_path, user_id) == "2026-01-02 08:00:00"


def test_get_last_message_time_is_none_without_messages(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")

    assert get_last_message_time(db_path, user_id) is None


@pytest.mark.parametrize("pragma, expected", [
    ("journal_mode", "wal"),
    ("busy_timeout", config.DB_BUSY_TIMEOUT_MS),
])
def test_connect_sets_concurrency_pragmas(tmp_path, pragma, expected):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    with contextlib.closing(_connect(db_path)) as conn:
        assert conn.execute(f"PRAGMA {pragma}").fetchone()[0] == expected


def test_init_db_adds_the_attachment_column_to_a_messages_table_that_predates_it(tmp_path):
    db_path = str(tmp_path / "older.db")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """CREATE TABLE messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                role       TEXT NOT NULL,
                content    TEXT NOT NULL,
                is_active  INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )"""
        )
        conn.commit()
    init_db(db_path)
    init_db(db_path)
    with contextlib.closing(_connect(db_path)) as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(messages)")}
    assert "attachment" in columns


@pytest.mark.parametrize("text", ["¿qué ves aquí?", "what do you see here?"])
def test_save_message_stores_the_typed_text_and_the_mark_that_an_image_came(tmp_path, text):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    save_message(db_path, user_id, "user", text, attachment="image")
    stored = get_messages(db_path, user_id)[-1]
    assert stored["content"] == text
    assert stored["attachment"] == "image"


def test_save_message_leaves_the_mark_empty_when_no_attachment_came(tmp_path):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", "es")
    save_message(db_path, user_id, "user", "hola")
    assert get_messages(db_path, user_id)[-1]["attachment"] is None


LINK_COLUMNS = ["id", "user_id", "fact_id", "related_fact_id", "relation", "message_id", "created_at"]


def _link_rows(db_path):
    with contextlib.closing(_connect(db_path)) as conn:
        return [tuple(row) for row in conn.execute(
            "SELECT user_id, fact_id, related_fact_id, relation, message_id FROM fact_links ORDER BY id")]


@pytest.mark.parametrize("older", [False, True])
def test_init_db_creates_fact_links_fresh_or_beside_older_tables_and_keeps_its_rows(tmp_path, older):
    db_path = str(tmp_path / "test.db")
    if older:
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, language TEXT NOT NULL DEFAULT 'en')")
            conn.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, content TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1)")
            conn.commit()
    init_db(db_path)
    with contextlib.closing(_connect(db_path)) as conn:
        assert [row["name"] for row in conn.execute("PRAGMA table_info(fact_links)")] == LINK_COLUMNS
        user_id = conn.execute("INSERT INTO users (name) VALUES ('Lena')").lastrowid
        first, second = (conn.execute("INSERT INTO facts (user_id, content) VALUES (?, ?)", (user_id, text)).lastrowid
                         for text in ("lives in Lisbon", "vive en Porto"))
        conn.execute("INSERT INTO fact_links (user_id, fact_id, related_fact_id, relation) VALUES (?, ?, ?, 'replaced_by')",
                     (user_id, first, second))
        conn.commit()
    init_db(db_path)
    assert _link_rows(db_path) == [(user_id, first, second, "replaced_by", None)]


FACT_PAIR = {"en": ("lives in Lisbon", "lives in Porto"), "es": ("vive en Lisboa", "vive en Porto")}


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("case", ["own active fact", "another user's fact", "already retired fact"])
def test_retire_fact_retires_and_links_only_the_users_active_fact(tmp_path, lang, case):
    from core.db import retire_fact
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id, other_id = create_user(db_path, "Lena", lang), create_user(db_path, "Mara", lang)
    old, new = FACT_PAIR[lang]
    old_id, new_id = save_fact(db_path, user_id, old), save_fact(db_path, user_id, new)
    said_id = save_message(db_path, user_id, "user", "me mudé a Porto" if lang == "es" else "I moved to Porto")
    if case == "already retired fact":
        deactivate_fact(db_path, user_id, old_id)
    before = get_user_records(db_path, user_id)["facts"]

    caller = other_id if case == "another user's fact" else user_id
    links = [(new_id, "replaced_by", said_id), (new_id, "restated_as", None)]
    assert retire_fact(db_path, caller, old_id, links) is (case == "own active fact")

    after = get_user_records(db_path, user_id)["facts"]
    if case != "own active fact":
        assert after == before and _link_rows(db_path) == []
        return
    assert [f["is_active"] for f in after] == [0, 1] and after[0]["retired_at"] and before[0]["retired_at"] is None
    assert _link_rows(db_path) == [(user_id, old_id, new_id, "replaced_by", said_id), (user_id, old_id, new_id, "restated_as", None)]


TOBY = ["has a dog named Toby", "tiene un perro llamado Toby"]


def _two_users(db_path):
    init_db(db_path)
    return create_user(db_path, "Ana"), create_user(db_path, "Lena")


@pytest.mark.parametrize("text", TOBY)
def test_fact_vectors_table_and_save_rules(tmp_path, text):
    db_path = str(tmp_path / "test.db")
    a, b = _two_users(db_path)
    mine, theirs = save_fact(db_path, a, text), save_fact(db_path, b, text)
    with contextlib.closing(_connect(db_path)) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(fact_vectors)")]
    assert columns == ["fact_id", "user_id", "model", "vector", "created_at"]
    assert core_db.save_fact_vectors(db_path, a, "m1", [(theirs, [0.5])]) == 0
    assert core_db.save_fact_vectors(db_path, a, "m1", [(mine, [0.5])]) == 1
    assert core_db.save_fact_vectors(db_path, a, "m1", [(mine, [0.5])]) == 0
    with contextlib.closing(_connect(db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM fact_vectors").fetchone()[0] == 1


@pytest.mark.parametrize("text", TOBY)
def test_get_facts_without_vector_lists_the_missing_newest_first(tmp_path, text):
    db_path = str(tmp_path / "test.db")
    a, b = _two_users(db_path)
    done, other_model, missing, retired = (save_fact(db_path, a, f"{text} {n}") for n in range(4))
    save_fact(db_path, b, text)
    deactivate_fact(db_path, a, retired)
    core_db.save_fact_vectors(db_path, a, "m1", [(done, [0.5])])
    core_db.save_fact_vectors(db_path, a, "m2", [(other_model, [0.5])])

    assert [f["id"] for f in core_db.get_facts_without_vector(db_path, a, "m1", 10)] == [missing, other_model]
    assert [f["id"] for f in core_db.get_facts_without_vector(db_path, a, "m1", 1)] == [missing]


@pytest.mark.parametrize("text", TOBY)
def test_get_fact_vectors_returns_only_the_users_active_vectors_of_the_model(tmp_path, text):
    db_path = str(tmp_path / "test.db")
    a, b = _two_users(db_path)
    kept, other_model, retired = (save_fact(db_path, a, f"{text} {n}") for n in range(3))
    theirs = save_fact(db_path, b, text)
    core_db.save_fact_vectors(db_path, a, "m1", [(kept, [0.5, -1.25]), (retired, [1.0])])
    core_db.save_fact_vectors(db_path, a, "m2", [(other_model, [2.0])])
    core_db.save_fact_vectors(db_path, b, "m1", [(theirs, [3.0])])
    deactivate_fact(db_path, a, retired)

    assert core_db.get_fact_vectors(db_path, a, "m1") == {kept: [0.5, -1.25]}
    with contextlib.closing(_connect(db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM fact_vectors WHERE fact_id=?", (retired,)).fetchone()[0] == 1


if __name__ == "__main__":
    unittest.main()