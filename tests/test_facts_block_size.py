import contextlib
import json
import logging
import re
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import config
from core import providers
from core.conversation import handle_turn
from core.db import create_user, deactivate_fact, get_facts, init_db, save_fact, save_fact_vectors
from core.prompt import render_facts
from core.session import Session
from tests.test_conversation_tools import _list_facts_call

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


def _turns(tmp_path, caplog, lang, fill, count=1, message=None, embed=None, replies=None, out=None, history=()):
    """Run count turns for a user whose facts fill() saves, and return the user id and the journal's lines.

    embed patches the meaning call, replies the model's answers, and out receives the calls sent and the last reply.
    history is the messages the session already holds after the system one.
    """
    db_path = str(tmp_path / "block.db")
    init_db(db_path)
    user_id = create_user(db_path, "Lena", lang)
    fill(db_path, user_id)
    session = Session(user_id=user_id, language=lang, conversation_history=[{"role": "system", "content": "sys"}, *history])
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.INFO, logger="core.conversation")
    caplog.set_level(logging.INFO, logger="core.fact_select")
    meaning = patch("core.embeddings.post_embeddings", return_value=embed) if embed else contextlib.nullcontext()
    with patch("core.conversation.providers.chat") as chat, meaning:
        chat.side_effect = replies
        if not replies:
            chat.return_value = providers.ChatResponse(content="ok", tool_calls=None)
        for _ in range(count):
            reply = handle_turn(session, message or HELLO[lang], "general", db_path, persona="PERSONA")
    if out is not None:
        out.update(sent=chat.call_args_list, reply=reply)
    return db_path, user_id, caplog.records


def _carried_lines(records):
    """The journal's lines about the facts a turn carried."""
    return [r.getMessage() for r in records if r.name == "core.fact_select" and " carried, the block is " in r.getMessage()]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_facts_block_past_12000_characters_leaves_one_line_with_the_user_id_and_its_size(tmp_path, caplog, lang):
    db_path, user_id, records = _turns(tmp_path, caplog, lang, lambda db, user: _block_of(db, user, lang, LIMIT + 1), count=2)
    facts = get_facts(db_path, user_id)
    assert len(render_facts(facts, lang)) == LIMIT + 1
    pattern = rf"^facts: user {user_id} — \d+ of {len(facts)} carried, the block is (\d+) characters, {LIMIT + 1} in all, past 12000$"
    matches = [re.match(pattern, line) for line in _carried_lines(records)]
    assert len(matches) == 2 and all(matches)
    assert all(int(match.group(1)) <= config.FACTS_TURN_MAX_CHARS for match in matches)
    assert not any(fact["content"] in r.getMessage() for fact in facts for r in records)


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
    said = _carried_lines(records)
    assert not any(", past " in line for line in said)
    assert len(said) == (0 if case == "no_facts" else 1)


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("size, suffix", [(301, ", 301 in all, past 300"), (300, "")])
def test_the_size_line_reads_its_limit_from_config(tmp_path, caplog, lang, size, suffix):
    with patch.object(config, "FACTS_BLOCK_JOURNAL_CHARS", 300, create=True):
        db_path, user_id, records = _turns(tmp_path, caplog, lang, lambda db, user: _block_of(db, user, lang, size))
    count = len(get_facts(db_path, user_id))
    assert _carried_lines(records) == [f"facts: user {user_id} — {count} of {count} carried, the block is {size} characters{suffix}"]


def _assert_fact_carried_within_the_bound(out, records, fact, unrelated):
    """The first call's prompt holds the fact and not every unrelated text, and one journal line sizes it within the bound."""
    system = out["sent"][0].args[1][0]["content"]
    assert fact in system
    assert sum(text in system for text in unrelated) < 200
    sizes = [int(re.search(r"the block is (\d+) characters", line).group(1)) for line in _carried_lines(records)]
    assert len(sizes) == 1 and sizes[0] <= config.FACTS_TURN_MAX_CHARS


@pytest.mark.parametrize("lang, fact, question", [("en", "is vegetarian", "what could I cook tonight?"),
                                                  ("es", "es vegetariano", "¿qué cocino esta noche?")])
def test_a_question_about_cooking_carries_the_vegetarian_fact_within_the_bound(tmp_path, caplog, lang, fact, question):
    unrelated = [_text(lang, 60, number) for number in range(200)]

    def fill(db_path, user_id):
        pairs = [(save_fact(db_path, user_id, fact), [1, 0])]
        pairs += [(save_fact(db_path, user_id, text), [0, 1]) for text in unrelated]
        save_fact_vectors(db_path, user_id, config.EMBED_MODEL, pairs)

    out = {}
    _, _, records = _turns(tmp_path, caplog, lang, fill, message=question, embed=([[1, 0]], None, 0.1), out=out)
    _assert_fact_carried_within_the_bound(out, records, fact, unrelated)


@pytest.mark.parametrize("lang, fact, message", [("en", "has a dog named Toby", "Toby is sick"),
                                                 ("es", "tiene un perro llamado Toby", "Toby está enfermo")])
@pytest.mark.parametrize("stored, embed, kind", [(True, (None, "timeout", 4.0), "timeout"),
                                                 (False, ([[1, 0]], None, 0.1), "incomplete")])
def test_toby_is_sick_carries_the_toby_fact_when_the_meaning_search_fails(tmp_path, caplog, lang, fact, message, stored, embed, kind):
    unrelated = [_text(lang, 60, number) for number in range(200)]

    def fill(db_path, user_id):
        ids = [save_fact(db_path, user_id, text) for text in [fact, *unrelated]]
        if stored:
            save_fact_vectors(db_path, user_id, config.EMBED_MODEL, [(fact_id, [0, 1]) for fact_id in ids])

    out = {}
    db_path, user_id, records = _turns(tmp_path, caplog, lang, fill, message=message, embed=embed, out=out)
    _assert_fact_carried_within_the_bound(out, records, fact, unrelated)
    warnings = [r.getMessage() for r in records if r.name == "core.fact_select" and r.levelno == logging.WARNING]
    assert warnings == [f"facts: user {user_id} — meaning search failed ({kind}), chosen by words and recency"]


def _asks(tool_call, answer):
    """The model's two answers: a tool call, then the closing text."""
    yield providers.ChatResponse(content=None, tool_calls=[tool_call])
    yield providers.ChatResponse(content=answer, tool_calls=None)


def _three_facts_turn(tmp_path, caplog, lang, tool_call_of, history_of=lambda facts: ()):
    """One turn over three facts of which the second and third are carried, the model calling tool_call_of(saved) then closing.

    Returns the texts, the saved ids, the turn's outputs, the user id, the database and the journal's records.
    """
    texts = [_text(lang, 60, number) for number in (71, 72, 73)]
    saved, out = [], {}

    def fill(db_path, user_id):
        saved.extend(save_fact(db_path, user_id, text) for text in texts)
        save_fact_vectors(db_path, user_id, config.EMBED_MODEL, list(zip(saved, [[0, 1], [1, 0], [0, 1]])))

    def replies():
        yield from _asks(*tool_call_of(saved))

    history = history_of([{"id": number, "content": text} for number, text in enumerate(texts, start=1)])
    bound = 2 * (len("- [1] ") + 60) + 1
    with patch.multiple(config, create=True, FACTS_TURN_RECENT=1, FACTS_TURN_MEANING=1, FACTS_TURN_MAX_CHARS=bound):
        db_path, user_id, records = _turns(tmp_path, caplog, lang, fill, embed=([[1, 0]], None, 0.1), out=out, history=history,
                                           replies=replies())
    assert saved == [1, 2, 3] and texts[0] not in out["sent"][0].args[1][0]["content"]
    return texts, saved, out, user_id, db_path, records


def _forget_call(fact_id):
    return SimpleNamespace(id="call_f1", function=SimpleNamespace(name="forget_fact", arguments=json.dumps({"fact_id": fact_id})))


def _tool_results(out):
    """What the tool messages of the second model call say."""
    return [m["content"] for m in out["sent"][1].args[1] if m.get("role") == "tool"]


def _refusals(records):
    return [r.getMessage() for r in records if "forget_fact refused" in r.getMessage()]


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("tool", ["list_facts", "forget_fact"])
def test_list_facts_shows_every_fact_and_forget_fact_refuses_one_neither_carried_nor_shown(tmp_path, caplog, lang, tool):
    texts, saved, out, user_id, db_path, records = _three_facts_turn(
        tmp_path, caplog, lang,
        lambda ids: (_list_facts_call(), "{{FACTS}}") if tool == "list_facts" else (_forget_call(ids[0]), "ok"))
    if tool == "list_facts":
        assert f"- [{saved[0]}] {texts[0]}" in out["reply"]
        return
    assert saved[0] in [fact["id"] for fact in get_facts(db_path, user_id)]
    assert _tool_results(out) == [f"No active fact with id {saved[0]}."]
    assert _refusals(records) == [f"facts: user {user_id} — forget_fact refused an id neither carried nor shown"]
    assert not any(text in r.getMessage() for text in texts for r in records)


LISTED = {"en": "Here is what I have:\n", "es": "Esto tengo guardado:\n"}
NAMED = {"en": "fact", "es": "el dato"}


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("case, pick, retired", [("carried", 1, True), ("shown", 0, True), ("named_only", 0, False)])
def test_forget_fact_retires_an_id_carried_or_shown_by_a_placed_list(tmp_path, caplog, lang, case, pick, retired):
    def history_of(facts):
        user = {"role": "user", "content": HELLO[lang]}
        if case == "shown":
            return [user, {"role": "assistant", "content": LISTED[lang] + render_facts(facts, lang)}]
        if case == "named_only":
            named = f"{NAMED[lang]} [{facts[0]['id']}]\n{facts[0]['content']}"
            return [user, {"role": "assistant", "content": named}]
        return []

    texts, saved, out, user_id, db_path, records = _three_facts_turn(
        tmp_path, caplog, lang, lambda ids: (_forget_call(ids[pick]), "ok"), history_of)
    active = [fact["id"] for fact in get_facts(db_path, user_id)]
    assert (saved[pick] not in active) is retired
    assert len(_refusals(records)) == (not retired)
