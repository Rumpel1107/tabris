import itertools
import json
import logging
import os
import pytest

import tempfile
from unittest.mock import patch

from core import providers
from core.conversation import handle_turn, run_with_tools, TOOLS_WITHDRAWN, WEB_FETCH_TOOL, WEB_SEARCH_TOOL
from core.db import init_db
from core.recall import SEARCH_CONVERSATION_TOOL
from tests.test_conversation_tools import _calls_then_answer, _refused, _session_with, FROM_MEMORY, TURNS
from types import SimpleNamespace

WITHDRAWAL = {"role": "system", "content": TOOLS_WITHDRAWN}


def _searching_model(question, answer, tool="web_search"):
    """A model that calls a tool for as long as it is offered tools, and answers once it is not."""
    ids = itertools.count(1)
    arguments = {"query": question} if tool == "web_search" else {"url": "https://example.com"}

    def chat(role, messages, tools=None, tool_choice=None):
        if tools:
            call = SimpleNamespace(id=f"s{next(ids)}", function=SimpleNamespace(name=tool, arguments=json.dumps(arguments)))
            return providers.ChatResponse(content=None, tool_calls=[call])
        return providers.ChatResponse(content=answer, tool_calls=None)

    return chat


def _searches(count, question, first=1):
    return [SimpleNamespace(id=f"s{first + n}", function=SimpleNamespace(name="web_search", arguments=json.dumps({"query": question}))) for n in range(count)]


@pytest.mark.parametrize("question, answer", TURNS)
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_four_searches_in_a_turn_withdraw_the_tools(mock_chat, mock_search, question, answer):
    mock_chat.side_effect = _searching_model(question, answer)

    result = run_with_tools("vision", [{"role": "user", "content": question}], tools=[WEB_SEARCH_TOOL])

    assert result.reply == answer
    assert mock_search.call_count == 4 and result.tools_ran == ["web_search"] * 4
    assert mock_chat.call_count == 5
    last = mock_chat.call_args_list[-1]
    assert not last.kwargs["tools"] and last.kwargs["tool_choice"] is None
    assert last.args[1][-1] == WITHDRAWAL
    assert [m["tool_call_id"] for m in last.args[1] if m["role"] == "tool"] == ["s1", "s2", "s3", "s4"]


@pytest.mark.parametrize("query, answer", [("receta harina", "No encontré esa receta."), ("recipe flour", "I could not find that recipe.")])
@patch("core.conversation.config.MAX_TURN_RECALLS", 4)
@patch("core.conversation.providers.chat")
def test_four_conversation_searches_in_a_turn_withdraw_the_tools(mock_chat, query, answer):
    ids = itertools.count(1)

    def chat(role, messages, tools=None, tool_choice=None):
        if tools:
            call = SimpleNamespace(id=f"r{next(ids)}", function=SimpleNamespace(name="search_conversation", arguments=json.dumps({"query": query})))
            return providers.ChatResponse(content=None, tool_calls=[call])
        return providers.ChatResponse(content=answer, tool_calls=None)

    mock_chat.side_effect = chat
    recall = lambda query="", from_date="", to_date="": "No stored message matches."

    result = run_with_tools("general", [{"role": "user", "content": query}], tools=[SEARCH_CONVERSATION_TOOL], extra_executors={"search_conversation": recall})

    assert result.reply == answer
    assert result.tools_ran == ["search_conversation"] * 4
    assert mock_chat.call_count == 5
    last = mock_chat.call_args_list[-1]
    assert not last.kwargs["tools"] and last.args[1][-1] == WITHDRAWAL


@pytest.mark.parametrize("question, answer", TURNS)
@pytest.mark.parametrize("cap, per_round, found, chats, ran", [
    (4, [2, 2], "resultados", 3, 4),
    (4, [3, 2], "resultados", 3, 5),
    (4, [5], "resultados", 2, 5),
    (4, [1, 1, 1, 1], "", 5, 4),
    (2, [1, 1], "resultados", 3, 2),
])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_searches_are_counted_over_the_turn_and_the_round_that_passes_the_cap_runs_whole(mock_chat, mock_search, cap, per_round, found, chats, ran, question, answer):
    mock_search.return_value = found
    rounds = [_searches(count, question, first=sum(per_round[:i]) + 1) for i, count in enumerate(per_round)]

    with patch("core.conversation.config.MAX_TURN_SEARCHES", cap):
        result = _calls_then_answer(mock_chat, rounds, question, answer)

    assert mock_chat.call_count == chats and mock_search.call_count == ran
    last = mock_chat.call_args_list[-1]
    assert not last.kwargs["tools"] and last.args[1][-1] == WITHDRAWAL
    assert result.reply == answer


@pytest.mark.parametrize("question, answer", TURNS)
@pytest.mark.parametrize("says_something", [True, False])
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_a_tool_asked_for_after_the_search_cap_is_not_run(mock_chat, mock_search, says_something, question, answer):
    rounds = [_searches(1, question, first=n) for n in range(1, 5)]
    last_calls = _searches(1, question, first=5)
    if says_something:
        assert _calls_then_answer(mock_chat, rounds, question, answer, last_calls=last_calls).reply == answer
    else:
        with pytest.raises(RuntimeError):
            _calls_then_answer(mock_chat, rounds, question, None, last_calls=last_calls)

    assert mock_search.call_count == 4 and mock_chat.call_count == 5


@pytest.mark.parametrize("question, answer", TURNS)
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_the_journal_counts_the_searches_and_carries_no_conversation(mock_chat, mock_search, question, answer, caplog):
    mock_chat.side_effect = _searching_model(question, answer)

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        run_with_tools("vision", [{"role": "user", "content": question}], tools=[WEB_SEARCH_TOOL])

    withdrawn = [r for r in caplog.records if r.name == "core.conversation" and "withdrawn" in r.getMessage()]
    assert len(withdrawn) == 1 and withdrawn[0].levelno == logging.INFO
    assert "vision" in withdrawn[0].getMessage() and "4 searches" in withdrawn[0].getMessage()
    assert question not in caplog.text and answer not in caplog.text and "resultados" not in caplog.text


@pytest.mark.parametrize("language, question, answer", [
    ("es", "cuál es la TRM de hoy", "No encontré la TRM de hoy."),
    ("en", "what is today's exchange rate", "I could not find today's exchange rate."),
])
@pytest.mark.parametrize("tool, ran", [("web_search", 4), ("web_fetch", 9)])
@patch("core.conversation.config.MAX_TOOL_ROUNDS", 10)
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_fetch", return_value="página")
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_a_turn_that_keeps_calling_tools_gets_the_answer_not_the_error(mock_chat, mock_search, mock_fetch, language, question, answer, tool, ran):
    mock_chat.side_effect = _searching_model(question, answer, tool)
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "cap.db")
        init_db(db_path)

        reply = handle_turn(_session_with(db_path, language), question, "general", db_path)

    assert reply == answer
    assert (mock_fetch if tool == "web_fetch" else mock_search).call_count == ran


@pytest.mark.parametrize("question, answer", TURNS)
@pytest.mark.parametrize("tool", ["web_search", "web_fetch"])
@patch("core.conversation.config.MAX_TOOL_ROUNDS", 4)
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_fetch", return_value="página")
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_the_last_round_runs_without_tools(mock_chat, mock_search, mock_fetch, tool, question, answer, caplog):
    mock_chat.side_effect = _searching_model(question, answer, tool)

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        result = run_with_tools("general", [{"role": "user", "content": question}], tools=[WEB_SEARCH_TOOL, WEB_FETCH_TOOL])

    assert result.reply == answer and mock_chat.call_count == 4
    assert (mock_fetch if tool == "web_fetch" else mock_search).call_count == 3
    last = mock_chat.call_args_list[-1]
    assert not last.kwargs["tools"] and last.kwargs["tool_choice"] is None
    assert last.args[1][-1] == WITHDRAWAL and last.args[1].count(WITHDRAWAL) == 1
    withdrawn = [r.getMessage() for r in caplog.records if r.name == "core.conversation" and "withdrawn" in r.getMessage()]
    assert len(withdrawn) == 1 and "general" in withdrawn[0] and "last round" in withdrawn[0]
    assert question not in caplog.text and answer not in caplog.text


@pytest.mark.parametrize("question, answer", TURNS)
@patch("core.conversation.config.MAX_TOOL_ROUNDS", 1)
@patch("core.conversation.providers.chat")
def test_a_forced_search_is_never_sent_without_tools(mock_chat, question, answer):
    mock_chat.return_value = providers.ChatResponse(content=answer, tool_calls=None)

    result = run_with_tools("general", [{"role": "user", "content": question}], tools=[WEB_SEARCH_TOOL], force_search=True, correct_when_unsearched=False)

    assert result.reply == answer and mock_chat.call_count == 1
    only = mock_chat.call_args_list[0]
    assert not only.kwargs["tools"] and only.kwargs["tool_choice"] is None
    assert only.args[1][-1] == WITHDRAWAL


@pytest.mark.parametrize("question, answer", TURNS)
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_guard_three_searches_keep_the_tools(mock_chat, mock_search, question, answer):
    _calls_then_answer(mock_chat, [_searches(1, question, first=n) for n in range(1, 4)], question, answer)

    fourth = mock_chat.call_args_list[3]
    assert fourth.kwargs["tools"] == [WEB_SEARCH_TOOL]
    assert WITHDRAWAL not in fourth.args[1]


@pytest.mark.parametrize("question, answer", TURNS)
@pytest.mark.parametrize("shape", ["fetches", "refused"])
@patch("core.conversation.config.MAX_TURN_SEARCHES", 4)
@patch("core.conversation.web_fetch", return_value="página")
@patch("core.conversation.web_search", return_value="resultados")
@patch("core.conversation.providers.chat")
def test_guard_what_is_not_a_search_run_does_not_count(mock_chat, mock_search, mock_fetch, shape, question, answer):
    if shape == "fetches":
        fetches = [SimpleNamespace(id=f"f{n}", function=SimpleNamespace(name="web_fetch", arguments='{"url": "https://example.com"}')) for n in range(1, 5)]
        mock_chat.side_effect = [providers.ChatResponse(content=None, tool_calls=[call]) for call in fetches] + [
            providers.ChatResponse(content=answer, tool_calls=None)]
        run_with_tools("general", [{"role": "user", "content": question}], tools=[WEB_SEARCH_TOOL, WEB_FETCH_TOOL])
    else:
        rounds = [_searches(1, question, first=n) for n in range(1, 4)] + [[_refused("r1")]]
        _calls_then_answer(mock_chat, rounds, question, answer)

    fifth = mock_chat.call_args_list[4]
    assert fifth.kwargs["tools"]
    assert WITHDRAWAL not in fifth.args[1]
