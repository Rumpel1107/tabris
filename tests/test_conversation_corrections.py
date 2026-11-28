import config
import json
import logging
import os
import pytest
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from unittest.mock import patch

from core import providers
from core.conversation import CALL_REFUSED, choose_role, FRESHNESS_REWRITE, LINK_CORRECTION, run_with_tools, safe_handle_turn, WEB_SEARCH_TOOL
from core.db import get_facts, get_messages
from core.prompt import FACTS_MARKER
from core.strings import msg
from tests.test_conversation import _answer, _reply_session, MISSING
from tests.test_conversation_tools import _calls_then_answer, _one_call_then_done, _refused, _search_for, FROM_MEMORY, INVENTED_LINK
from types import SimpleNamespace


TYPE_REFUSED = CALL_REFUSED.format(reason="an argument is not of the type the tool declares")
WITHDRAWN = [[_refused("r1")], [_refused("r2")]]


@pytest.mark.parametrize("language, question, answer, rewritten", FROM_MEMORY)
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_an_answer_repeated_word_for_word_after_the_withdrawal_is_withheld(mock_chat, mock_search, language, question, answer, rewritten):
    result = _calls_then_answer(mock_chat, WITHDRAWN, question, answer, then=[answer], force_search=True, language=language)

    assert result.reply == msg("fresh_value_withheld", language)


@pytest.mark.parametrize("language, question, answer, rewritten", FROM_MEMORY)
@pytest.mark.parametrize("searched", [False, True], ids=["unclassified", "a-search-ran"])
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_a_withdrawal_leaves_the_answer_alone_when_nothing_asks_for_a_rewrite(mock_chat, mock_search, searched, language, question, answer, rewritten):  # guard
    rounds = [[_refused("r1")], [_search_for(question)], [_refused("r2")]] if searched else WITHDRAWN
    result = _calls_then_answer(
        mock_chat, rounds, question, answer, then=[rewritten],
        force_search=True, correct_when_unsearched=searched, language=language,
    )

    assert (result.reply, mock_chat.call_count) == (answer, len(rounds) + 1)
    assert FRESHNESS_REWRITE not in [m.get("content") for m in mock_chat.call_args_list[-1].args[1]]


@pytest.mark.parametrize("language, question, answer, rewritten", FROM_MEMORY)
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_an_answer_after_the_withdrawal_is_not_sent_back_for_its_links(mock_chat, mock_search, language, question, answer, rewritten):
    linked = f"{answer} {INVENTED_LINK}1"
    _calls_then_answer(mock_chat, WITHDRAWN, question, linked, then=[linked] * config.MAX_LINK_CORRECTIONS, seen_urls=set())

    # the model can no longer search for a source, so asking it to is a round it cannot use
    assert mock_chat.call_count == 3
    correction = LINK_CORRECTION.split("{urls}")[0].strip()
    assert not any(correction in (m.get("content") or "") for m in mock_chat.call_args_list[-1].args[1])


@pytest.mark.parametrize("query", ["clima hoy", "weather today"])
@pytest.mark.parametrize("max_results", ["3", True])
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_a_search_argument_not_of_the_type_it_takes_cannot_run(mock_chat, mock_search, max_results, query):
    _one_call_then_done(mock_chat, "web_search", json.dumps({"query": query, "max_results": max_results}))

    result = run_with_tools("general", [{"role": "user", "content": query}], tools=[WEB_SEARCH_TOOL])

    assert result.tools_ran == []
    mock_search.assert_not_called()
    assert mock_chat.call_args_list[1].args[1][-1]["content"] == TYPE_REFUSED


@pytest.mark.parametrize("declared, value, runs", [
    ("array", "clima hoy", False),
    ("array", ["clima hoy", "weather today"], True),
    ("object", "weather today", False),
    ("object", {"es": "clima hoy", "en": "weather today"}, True),
], ids=["array-given-text", "array-given-a-list-guard", "object-given-text", "object-given-an-object-guard"])
@patch("core.conversation.providers.chat")
def test_a_value_not_of_the_type_a_tool_declares_cannot_run(mock_chat, declared, value, runs):
    tool = {"type": "function", "function": {"name": "lookup", "parameters": {
        "type": "object", "properties": {"terms": {"type": declared}}, "required": ["terms"],
    }}}
    _one_call_then_done(mock_chat, "lookup", json.dumps({"terms": value}))

    result = run_with_tools(
        "general", [{"role": "user", "content": "hola"}], tools=[tool],
        extra_executors={"lookup": lambda terms: "resultados"},
    )

    assert result.tools_ran == (["lookup"] if runs else [])
    assert mock_chat.call_args_list[1].args[1][-1]["content"] == ("resultados" if runs else TYPE_REFUSED)


@pytest.mark.parametrize("query", ["clima hoy", "weather today"])
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_an_argument_no_tool_takes_is_journaled_by_its_count_alone(mock_chat, mock_search, query, caplog):  # guard
    _one_call_then_done(mock_chat, "web_search", json.dumps({"query": query, "sort_order": "zyxwv"}))

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        run_with_tools("general", [{"role": "user", "content": query}], tools=[WEB_SEARCH_TOOL])

    dropped = [r for r in caplog.records if r.name == "core.conversation" and "it does not take, dropped" in r.getMessage()]
    assert [r.levelno for r in dropped] == [logging.INFO]
    assert "sort_order" not in caplog.text and "zyxwv" not in caplog.text


@pytest.mark.parametrize("language, user_input, fact", [
    ("es", "recuerda que tengo un gato", "Tiene un gato"),
    ("en", "remember that I have a cat", "Has a cat"),
])
@pytest.mark.parametrize("remembers, ending", [
    (True, _answer(MISSING)),
    (True, providers.EmptyReply("every link answered empty")),
    (False, _answer(FACTS_MARKER)),
], ids=["remembered-then-only-the-refusal", "remembered-then-every-link-empty", "only-the-facts-marker"])
def test_safe_handle_turn_says_no_answer_and_what_the_turn_applied(tmp_path, language, user_input, fact, remembers, ending):
    db_path, user_id, session = _reply_session(tmp_path, language)
    remember = SimpleNamespace(id="m1", function=SimpleNamespace(name="remember_fact", arguments=json.dumps({"content": fact})))
    responses = ([providers.ChatResponse(content=None, tool_calls=[remember])] if remembers else []) + [ending]

    with patch("core.conversation.providers.chat", side_effect=responses):
        reply = safe_handle_turn(session, user_input, "general", db_path)

    applied = f" {msg('still_applied', language, actions=msg('action_remember_fact', language))}" if remembers else ""
    assert reply == msg("no_answer", language, agent=config.AGENT_NAME) + applied
    assert session.conversation_history == [{"role": "system", "content": "sys"}]
    assert get_messages(db_path, user_id) == []
    assert [f["content"] for f in get_facts(db_path, user_id)] == ([fact] if remembers else [])


@pytest.mark.parametrize("language, user_input", [("es", "¿qué ves en la foto?"), ("en", "what do you see in the photo?")])
@pytest.mark.parametrize("failure", [providers.EmptyReply("every link answered empty"), RuntimeError("all providers down")], ids=["empty", "failed"])
@patch("core.conversation.route_message", return_value="general")
def test_a_rolled_back_turn_takes_its_image_with_it(mock_route, tmp_path, language, user_input, failure):
    db_path, _, session = _reply_session(tmp_path, language)

    with patch("core.conversation.providers.chat", side_effect=failure):
        safe_handle_turn(session, user_input, "vision", db_path, images=["data:image/png;base64,AAA"])

    assert session.images == {}
    assert choose_role(session, user_input) == "general"
