import copy
import logging
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from datetime import datetime, timezone as dt_timezone
from unittest.mock import patch

import pytest
from hypothesis import example, given, strategies as st

import config
from core import prompt, providers
from core.conversation import build_messages, handle_turn
from core.db import get_messages, init_db
from core.prompt import stamp_time, strip_time_stamp
from tests.test_conversation_tools import _session_with

MARK = getattr(prompt, "HISTORY_CUT_MARK", "[mark not built yet]")


def msgs(*pairs):
    return [{"role": role, "content": content} for role, content in pairs]


def cut(content, limit):
    if limit > len(MARK):
        return content[:limit - len(MARK)] + MARK
    return content[:max(limit, 0)]


def _turn(tmp_path, monkeypatch, language, history, text, answer):
    """Run handle_turn on a temporary database with a model that always answers `answer`."""
    db_path = str(tmp_path / "w.db")
    init_db(db_path)
    session = _session_with(db_path, language)
    session.conversation_history += history
    calls = []

    def chat(role, messages, tools=None, tool_choice=None):
        calls.append(list(messages))
        return providers.ChatResponse(content=answer, tool_calls=None)

    monkeypatch.setattr("core.conversation.providers.chat", chat)
    return handle_turn(session, text, "general", db_path), session, db_path, calls


@pytest.mark.parametrize("language, text, clean", [("es", "Resume la charla", "Resumen listo."), ("en", "Summarize the chat", "Summary done.")])
def test_the_cut_mark_is_cleaned_from_the_reply_before_it_is_returned_and_stored(tmp_path, monkeypatch, caplog, language, text, clean):
    with caplog.at_level(logging.INFO, logger="core.conversation"):
        reply, session, db_path, _ = _turn(tmp_path, monkeypatch, language, [], text, clean + MARK)

    assert reply == clean and session.conversation_history[-1]["content"] == clean
    assert [m["content"] for m in get_messages(db_path, session.user_id) if m["role"] == "assistant"] == [clean]
    removed = [r.getMessage() for r in caplog.records if r.name == "core.conversation" and "cut mark(s) removed" in r.getMessage()]
    assert len(removed) == 1 and "1" in removed[0]
    assert clean not in caplog.text and "the rest of this message was cut" not in caplog.text


@pytest.mark.parametrize("text, clean, count", [
    ("Resumen" + MARK, "Resumen", 1),
    ("Summary" + MARK, "Summary", 1),
    ("Hola\n" + MARK.strip() + "\nAdiós", "Hola\nAdiós", 1),
    ("Hello\n" + MARK.strip() + "\nBye", "Hello\nBye", 1),
    ("Hola" + MARK.lstrip(), "Hola", 1),
    ("Hello" + MARK.lstrip(), "Hello", 1),
    ("Hola" + MARK.replace("…", "..."), "Hola", 1),
    ("Hello" + MARK.replace("…", "..."), "Hello", 1),
    ("Hola" + MARK.upper(), "Hola", 1),
    ("Hello" + MARK.upper(), "Hello", 1),
    ("Hola" + MARK.replace(" ", "  "), "Hola", 1),
    ("Hello" + MARK.replace(" ", "  "), "Hello", 1),
    ("Hola" + MARK + "\nmás" + MARK, "Hola\nmás", 2),
    ("Hello" + MARK + "\nmore" + MARK, "Hello\nmore", 2),
    (MARK.lstrip() + "\n[2026-01-01 10:00] Hola", "[2026-01-01 10:00] Hola", 1),
    (MARK.lstrip() + "\n[2026-01-01 10:00] Hello", "[2026-01-01 10:00] Hello", 1),
    ("Ver [1] y [nota]", "Ver [1] y [nota]", 0),
    ("See [1] and [note]", "See [1] and [note]", 0),
    ("[the rest]", "[the rest]", 0),
])
def test_strip_cut_marks_removes_the_mark_anywhere_in_its_tolerant_forms_and_nothing_else(text, clean, count):
    assert prompt.strip_cut_marks(text) == (clean, count)
    if count and clean.startswith("[2026"):
        assert strip_time_stamp(clean) == text.rsplit(" ", 1)[1]


def _no_bracket(text):
    return "[" not in text


@given(st.text(max_size=80).filter(_no_bracket), st.text(max_size=80).filter(_no_bracket))
def test_rule_strip_cut_marks_removes_one_mark_and_keeps_every_other_character(a, b):
    clean, count = prompt.strip_cut_marks(a + MARK + b)
    assert count == 1 and "[" not in clean
    assert "".join(clean.split()) == "".join((a + b).split())
    assert prompt.strip_cut_marks(a) == (a, 0)


@pytest.mark.parametrize("limit", [len(MARK) + 1, len(MARK), len(MARK) - 1, 1, 0])
@pytest.mark.parametrize("reply", ["Claro: " + "x" * 93, "Sure: " + "x" * 94])
def test_an_older_message_over_a_limit_not_larger_than_the_mark_is_cut_to_its_head(monkeypatch, reply, limit):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", limit)
    monkeypatch.setattr(config, "HISTORY_MAX_CHARS", 100000)
    monkeypatch.setattr(config, "MAX_HISTORY", 30)
    sent = build_messages(msgs(("system", "s"), ("user", "a"), ("assistant", reply), ("user", "b"), ("assistant", "ok"), ("user", "c")))
    assert sent[2]["content"] == (reply[:1] + MARK if limit == len(MARK) + 1 else reply[:max(limit, 0)])


@pytest.mark.parametrize("language, recipe, address, text, answer", [
    ("es", "Receta: ", "https://recetas.example/arepas", "¿y la receta?", "Aquí está: https://recetas.example/arepas"),
    ("en", "Recipe: ", "https://recipes.example/arepas", "and the recipe?", "Here it is: https://recipes.example/arepas"),
])
def test_an_address_past_the_cut_of_an_older_message_still_counts_as_seen(tmp_path, monkeypatch, language, recipe, address, text, answer):
    for name, value in [("HISTORY_MESSAGE_MAX_CHARS", 100), ("HISTORY_MAX_CHARS", 40000), ("MAX_HISTORY", 30), ("MAX_TOOL_ROUNDS", 10), ("MAX_LINK_CORRECTIONS", 2)]:
        monkeypatch.setattr(config, name, value)
    history = msgs(("user", "a"), ("assistant", recipe + "x" * 200 + " " + address), ("user", "b"), ("assistant", "ok"))

    reply, _, _, calls = _turn(tmp_path, monkeypatch, language, history, text, answer)

    assert reply == answer and len(calls) == 1
    assert not any(address in str(m.get("content")) for m in calls[0])


@pytest.mark.parametrize("language, old, text, answer", [
    ("es", "mira https://viejo.example/nota", "¿y eso?", "Hola.\n\nhttps://viejo.example/nota"),
    ("en", "look https://old.example/note", "and that?", "Hi.\n\nhttps://old.example/note"),
])
def test_guard_an_address_outside_the_window_is_still_unseen(tmp_path, monkeypatch, language, old, text, answer):
    for name, value in [("MAX_HISTORY", 1), ("MAX_TOOL_ROUNDS", 10), ("MAX_LINK_CORRECTIONS", 2)]:
        monkeypatch.setattr(config, name, value)

    reply, _, _, calls = _turn(tmp_path, monkeypatch, language, msgs(("user", old), ("assistant", "ok")), text, answer)

    assert "example/nota" not in reply and "example/note" not in reply
    assert len(calls) > 1


@pytest.mark.parametrize("reply", ["Aquí está la receta completa: " + "paso " * 3000, "Here is the full recipe: " + "step " * 3000])
def test_older_reply_over_the_cut_is_sent_as_its_cut_copy(monkeypatch, reply):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 10000)
    monkeypatch.setattr(config, "HISTORY_MAX_CHARS", 40000)
    sent = build_messages(msgs(("system", "s"), ("user", "a"), ("assistant", reply), ("user", "b"), ("assistant", "ok"), ("user", "c")))
    assert len(sent[2]["content"]) == 10000
    assert sent[2]["content"] == cut(reply, 10000)


@pytest.mark.parametrize("text", ["Te pego el documento: " + "a" * 300, "Pasting the document: " + "a" * 300])
def test_older_user_message_cut_keeps_its_time_stamp(monkeypatch, text):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 100)
    stamped = stamp_time(text, datetime(2026, 11, 11, 9, 30, tzinfo=dt_timezone.utc), "UTC")
    sent = build_messages(msgs(("system", "s"), ("user", stamped), ("assistant", "ok"), ("user", "b")))
    assert sent[1]["content"].startswith("[2026-11-11 09:30] ")
    assert sent[1]["content"] == cut(stamped, 100)


def test_budget_counts_the_cut_length(monkeypatch):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 10000)
    monkeypatch.setattr(config, "HISTORY_MAX_CHARS", 12000)
    history = msgs(("system", "s"), ("user", "a" * 100), ("assistant", "b" * 20000), ("user", "c" * 100), ("assistant", "d" * 100), ("user", "e" * 100))
    sent = build_messages(history)
    assert len(sent) == 6
    assert sent[2]["content"] == cut("b" * 20000, 10000)


@pytest.mark.parametrize("reply", ["Resumen: " + "x" * 23976, "Summary: " + "x" * 23976])
def test_guard_the_latest_reply_is_sent_whole(monkeypatch, reply):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 10000)
    monkeypatch.setattr(config, "HISTORY_MAX_CHARS", 40000)
    sent = build_messages(msgs(("system", "s"), ("user", "a"), ("assistant", reply), ("user", "b")))
    assert [m["content"] for m in sent[2:]] == [reply, "b"]


@pytest.mark.parametrize("reply", ["Claro: " + "x" * 143, "Sure: " + "x" * 144])
def test_exempt_reply_is_found_by_position_not_content(monkeypatch, reply):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 100)
    same = {"role": "assistant", "content": reply}
    sent = build_messages([{"role": "system", "content": "s"}, {"role": "user", "content": "a"}, same, {"role": "user", "content": "b"}, same, {"role": "user", "content": "c"}])
    assert sent[2]["content"] == cut(reply, 100)
    assert sent[4]["content"] == reply


def test_guard_an_older_turn_without_text_is_kept(monkeypatch):
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 100)
    calls = {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]}
    sent = build_messages([{"role": "system", "content": "s"}, calls, {"role": "user", "content": "a"}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "b"}])
    assert len(sent) == 5
    assert sent[1] is calls


def _history(system, rest):
    return [{"role": "system", "content": system}] + rest


@given(st.text(max_size=150), st.lists(st.fixed_dictionaries({"role": st.sampled_from(["user", "assistant"]), "content": st.text(max_size=150)}), max_size=12), st.integers(min_value=-5, max_value=80))
@example("s" * 150, [{"role": "user", "content": "Hola, " + "x" * 144}, {"role": "assistant", "content": "ok"}], 60)
@example("s" * 150, [{"role": "user", "content": "Hello, " + "x" * 143}, {"role": "assistant", "content": "ok"}], 60)
def test_rule_each_message_is_whole_or_cut_and_the_input_is_untouched(system, rest, limit):
    history = _history(system, rest)
    before = copy.deepcopy(history)
    with patch.object(config, "HISTORY_MESSAGE_MAX_CHARS", limit), patch.object(config, "HISTORY_MAX_CHARS", 100000), patch.object(config, "MAX_HISTORY", 30):
        sent = build_messages(history)
    latest = max((i for i, m in enumerate(history) if m["role"] == "assistant"), default=None)
    assert len(sent) == len(history) and sent[0] == history[0]
    for i, (out, orig) in enumerate(zip(sent, history)):
        if i in (0, latest) or len(orig["content"]) <= limit:
            assert out == orig
        else:
            assert out["content"] == cut(orig["content"], limit)
            assert len(out["content"]) <= max(limit, 0)
    assert history == before


ID_TEXTS = {"en": ("I moved to Porto", "Great, noted.", "I adopted a cat", "Lovely!"),
            "es": ("Me mudé a Porto", "¡Qué bien!", "Adopté un gato", "¡Qué lindo!")}


def _with_ids(history):
    return [{**m, "id": i} if m["role"] != "system" else m for i, m in enumerate(history, 1)]


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_message_id_never_reaches_the_model_whole_or_cut(monkeypatch, language):
    first, long_reply, second, last = ID_TEXTS[language]
    monkeypatch.setattr(config, "HISTORY_MESSAGE_MAX_CHARS", 100)
    history = _with_ids(msgs(("system", "s"), ("user", first), ("assistant", long_reply + " x" * 80),
                             ("user", second), ("assistant", last + " y" * 80)))
    before = copy.deepcopy(history)

    sent = build_messages(history)

    assert [m["content"] for m in sent[2:3]] == [cut(history[2]["content"], 100)]
    assert sent[4]["content"] == history[4]["content"]
    assert len(sent) == 5 and all("id" not in m for m in sent)
    assert history == before


@pytest.mark.parametrize("language", ["en", "es"])
def test_a_message_id_never_reaches_the_model_through_a_turn(tmp_path, monkeypatch, language):
    first, reply, second, last = ID_TEXTS[language]
    db_path = str(tmp_path / "w.db")
    init_db(db_path)
    session = _session_with(db_path, language)
    session.conversation_history += _with_ids(msgs(("user", first), ("assistant", reply)))[0:2]
    calls = []

    def chat(role, messages, tools=None, tool_choice=None):
        calls.append([dict(m) for m in messages])
        return providers.ChatResponse(content=last, tool_calls=None)

    monkeypatch.setattr("core.conversation.providers.chat", chat)
    handle_turn(session, second, "general", db_path)

    assert calls and all("id" not in m for call in calls for m in call)
    sent = [m["content"] for m in calls[0]][1:4]
    assert sent[:2] == [first, reply] and sent[2].endswith(second)
    assert [m.get("id") for m in session.conversation_history[1:3]] == [1, 2]
