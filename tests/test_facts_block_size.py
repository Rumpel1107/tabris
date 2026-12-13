import contextlib
import logging
import sqlite3
from unittest.mock import patch

import pytest

import config
from core import providers
from core.conversation import handle_turn
from core.db import create_user, deactivate_fact, get_facts, init_db, save_fact
from core.prompt import render_facts
from core.session import Session

LIMIT = 12000
TEXT = {"en": "keeps bees and reads Emma ", "es": "cría abejas y lee Emma "}
HELLO = {"en": "hello", "es": "hola"}


def _text(lang, length, number=0):
    return (f"{number} " + TEXT[lang] * (length // len(TEXT[lang]) + 1))[:length]


def _block_of(db_path, user_id, lang, size):
    """Save facts until the rendered block is exactly size characters long."""
    for number in range(size // 1500):
        save_fact(db_path, user_id, _text(lang, 1000, number))
    last = save_fact(db_path, user_id, "x")
    deficit = size - len(render_facts(get_facts(db_path, user_id), lang))
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute("UPDATE facts SET content = ? WHERE id = ?", (_text(lang, 1 + deficit, 99), last))
        conn.commit()
    assert len(render_facts(get_facts(db_path, user_id), lang)) == size


def _turns(tmp_path, caplog, lang, fill, count=1):
    """Run count turns for a user whose facts fill() saves, and return the user id and the journal's lines."""
    db_path = str(tmp_path / "block.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", lang)
    fill(db_path, user_id)
    session = Session(user_id=user_id, language=lang, conversation_history=[{"role": "system", "content": "sys"}])
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.INFO, logger="core.conversation")
    with patch("core.conversation.providers.chat") as chat:
        chat.return_value = providers.ChatResponse(content="ok", tool_calls=None)
        for _ in range(count):
            handle_turn(session, HELLO[lang], "general", db_path, persona="PERSONA")
    return db_path, user_id, caplog.records


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_facts_block_past_12000_characters_leaves_one_line_with_the_user_id_and_its_size(tmp_path, caplog, lang):
    db_path, user_id, records = _turns(tmp_path, caplog, lang, lambda db, user: _block_of(db, user, lang, LIMIT + 1), count=2)
    size = len(render_facts(get_facts(db_path, user_id), lang))
    said = [r.getMessage() for r in records if r.name == "core.conversation"]
    assert size == LIMIT + 1
    assert said.count(f"facts: user {user_id} — the facts block is {size} characters, past 12000") == 2
    assert not any(fact["content"] in r.getMessage() for fact in get_facts(db_path, user_id) for r in records)


def _retired_beyond_the_limit(lang):
    def fill(db_path, user_id):
        save_fact(db_path, user_id, _text(lang, 200))
        gone = save_fact(db_path, user_id, _text(lang, LIMIT + 1000))
        deactivate_fact(db_path, user_id, gone)
    return fill


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("case", ["exactly_12000", "one_short_fact", "no_facts", "retired_fact_beyond_the_limit"])
def test_guard_a_facts_block_at_or_below_the_limit_leaves_no_size_line(tmp_path, caplog, lang, case):
    fill = {"exactly_12000": lambda db, user: _block_of(db, user, lang, LIMIT),
            "one_short_fact": lambda db, user: save_fact(db, user, _text(lang, 40)),
            "no_facts": lambda db, user: None,
            "retired_fact_beyond_the_limit": _retired_beyond_the_limit(lang)}[case]
    _, _, records = _turns(tmp_path, caplog, lang, fill)
    assert not any(r.name == "core.conversation" and r.getMessage().startswith("facts: user ") for r in records)


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("size, lines", [(301, 1), (300, 0)])
def test_the_size_line_reads_its_limit_from_config(tmp_path, caplog, lang, size, lines):
    with patch.object(config, "FACTS_BLOCK_JOURNAL_CHARS", 300, create=True):
        _, user_id, records = _turns(tmp_path, caplog, lang, lambda db, user: _block_of(db, user, lang, size))
    said = [r.getMessage() for r in records if r.name == "core.conversation" and r.getMessage().startswith("facts: user ")]
    assert said == [f"facts: user {user_id} — the facts block is {size} characters, past 300"] * lines
