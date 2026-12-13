import contextlib
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.db import (create_user, deactivate_message, get_user_records, init_db, retire_fact, save_fact,
                     save_message)

WORDS = {"en": ("lives in Lisbon", "lives in Porto", "I moved to Porto"),
         "es": ("vive en Lisboa", "vive en Porto", "me mudé a Porto")}


def _link_rows(db_path):
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        return [tuple(row) for row in conn.execute(
            "SELECT user_id, fact_id, related_fact_id, relation, message_id FROM fact_links ORDER BY id")]


def _setup(tmp_path, lang):
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    user_id, other_id = create_user(db_path, "Lena", lang), create_user(db_path, "Mara", lang)
    old, new, said = WORDS[lang]
    ids = (save_fact(db_path, user_id, old), save_fact(db_path, user_id, new), save_fact(db_path, other_id, new))
    return db_path, user_id, other_id, ids, said


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("case", ["another user's fact as replaced_by", "another user's fact as restated_as", "an id past every fact"])
def test_retire_fact_refuses_a_link_to_a_fact_that_is_not_the_users(tmp_path, lang, case):
    db_path, user_id, _, (old_id, new_id, foreign_id), _ = _setup(tmp_path, lang)
    bad = {"another user's fact as replaced_by": (foreign_id, "replaced_by", None),
           "another user's fact as restated_as": (foreign_id, "restated_as", None),
           "an id past every fact": (foreign_id + 1000, "replaced_by", None)}[case]
    assert retire_fact(db_path, user_id, old_id, [(new_id, "replaced_by", None), bad]) is False
    fact = next(f for f in get_user_records(db_path, user_id)["facts"] if f["id"] == old_id)
    assert fact["is_active"] == 1 and fact["retired_at"] is None and _link_rows(db_path) == []


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("case", ["another user's message", "an id past every message"])
def test_a_message_id_is_kept_only_when_it_is_a_message_of_the_user(tmp_path, lang, case):
    db_path, user_id, other_id, (old_id, new_id, _), said = _setup(tmp_path, lang)
    foreign = save_message(db_path, other_id, "user", said)
    message_id = foreign if case == "another user's message" else foreign + 1000
    assert retire_fact(db_path, user_id, old_id, [(new_id, "replaced_by", message_id)]) is True
    fact = next(f for f in get_user_records(db_path, user_id)["facts"] if f["id"] == old_id)
    assert fact["is_active"] == 0 and _link_rows(db_path) == [(user_id, old_id, new_id, "replaced_by", None)]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_guard_a_retired_message_of_the_users_stays_on_the_link(tmp_path, lang):
    db_path, user_id, _, (old_id, new_id, _), said = _setup(tmp_path, lang)
    message_id = save_message(db_path, user_id, "user", said)
    deactivate_message(db_path, user_id, message_id)
    assert retire_fact(db_path, user_id, old_id, [(new_id, "replaced_by", message_id)]) is True
    assert _link_rows(db_path) == [(user_id, old_id, new_id, "replaced_by", message_id)]
