import logging
import os
import pytest
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tempfile
from unittest.mock import patch

from core import providers
from core.conversation import handle_turn, REMEMBER_FACT_TOOL, run_with_tools, WEB_FETCH_TOOL, WEB_SEARCH_TOOL
from core.db import create_user, init_db
from core.search import FailedFetch
from core.session import Session
from core.strings import msg
from types import SimpleNamespace


# item 35j: a fresh verdict removes the model's choice on the first round; the code guarantees the search happens
FORCED_SEARCH = {"type": "function", "function": {"name": "web_search"}}


@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_run_with_tools_forces_the_search_on_the_first_round_only(mock_chat, mock_search):
    tool_call = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(name="web_search", arguments='{"query": "TRM hoy"}'),
    )
    mock_chat.side_effect = [
        providers.ChatResponse(content=None, tool_calls=[tool_call]),
        providers.ChatResponse(content="La TRM hoy es 4.100", tool_calls=None),
    ]
    mock_search.return_value = "TRM 4.100"

    result = run_with_tools("general", [{"role": "user", "content": "¿a cuánto está el dólar hoy?"}], tools=[WEB_SEARCH_TOOL], force_search=True).reply

    assert result == "La TRM hoy es 4.100"
    assert mock_chat.call_args_list[0][1]["tool_choice"] == FORCED_SEARCH
    assert mock_chat.call_args_list[1][1]["tool_choice"] is None


@patch("core.conversation.providers.chat")
def test_run_with_tools_leaves_the_choice_to_the_model_when_nothing_is_forced(mock_chat):
    mock_chat.return_value = providers.ChatResponse(content="Tomorrow I cannot go", tool_calls=None)

    run_with_tools("general", [{"role": "user", "content": "Tradúceme: mañana no puedo ir"}], tools=[WEB_SEARCH_TOOL])

    assert mock_chat.call_args[1]["tool_choice"] is None


def _spanish_session(tmp):
    """A fresh database in the folder and a Spanish-speaking user's session on it."""
    db_path = os.path.join(tmp, "freshness.db")
    init_db(db_path)
    user_id = create_user(db_path, "Rumpel", "es")
    return db_path, Session(user_id=user_id, language="es", conversation_history=[{"role": "system", "content": "sys"}])


@pytest.mark.parametrize("verdict, tool_choice", [
    ("fresh", FORCED_SEARCH),
    ("no verdict", FORCED_SEARCH),
    ("stable", None),
])
@patch("core.conversation.providers.chat")
def test_handle_turn_forces_the_search_unless_the_verdict_is_stable(mock_chat, verdict, tool_choice, caplog):
    mock_chat.return_value = providers.ChatResponse(content="Respuesta de Tabris", tool_calls=None)
    with tempfile.TemporaryDirectory() as tmp:
        db_path, session = _spanish_session(tmp)

        with patch("core.conversation.freshness.classify", return_value=verdict), caplog.at_level(logging.INFO, logger="core.conversation"):
            handle_turn(session, "¿Cuánto vale el dólar hoy?", "general", db_path)

    assert f"freshness: {verdict}" in caplog.text
    # the first round carries the forcing; a double that never searches earns a correction round after it
    assert mock_chat.call_args_list[0][1]["tool_choice"] == tool_choice


@patch("core.conversation.providers.chat")
def test_handle_turn_classifies_the_users_own_words(mock_chat):
    mock_chat.return_value = providers.ChatResponse(content="Respuesta de Tabris", tool_calls=None)
    with tempfile.TemporaryDirectory() as tmp:
        db_path, session = _spanish_session(tmp)

        with patch("core.conversation.freshness.classify", return_value="stable") as mock_classify:
            handle_turn(session, "What do you remember about me?", "general", db_path, images=["data:image/png;base64,AAA"])

    # the message as the user wrote it: no time stamp, no image, no history
    mock_classify.assert_called_once_with("What do you remember about me?")


def _search_call(query):
    return SimpleNamespace(id="call_1", function=SimpleNamespace(name="web_search", arguments=f'{{"query": "{query}"}}'))


@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_run_with_tools_corrects_a_forced_turn_that_answered_without_searching(mock_chat, mock_search, caplog):
    mock_chat.side_effect = [
        providers.ChatResponse(content="La TRM hoy es 4.100", tool_calls=None),
        providers.ChatResponse(content=None, tool_calls=[_search_call("TRM hoy")]),
        providers.ChatResponse(content="La TRM hoy es 3.116", tool_calls=None),
    ]
    mock_search.return_value = "TRM 3.116"
    messages = [{"role": "user", "content": "¿a cuánto está el dólar hoy?"}]

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        result = run_with_tools("general", messages, tools=[WEB_SEARCH_TOOL], force_search=True, language="es").reply

    assert result == "La TRM hoy es 3.116"
    assert "freshness: forced search missing, corrected" in caplog.text
    # the answer without a search never leaves the loop, and the correction rides as an instruction
    assert messages[1] == {"role": "assistant", "content": "La TRM hoy es 4.100"}
    assert messages[2]["role"] == "system"


@pytest.mark.parametrize("question, answer", [
    ("¿qué recuerdas de mí?", "Esto es lo que recuerdo de ti: ..."),
    ("what do you remember about me?", "Here is what I remember about you: ..."),
])
@patch("core.conversation.providers.chat")
def test_run_with_tools_leaves_an_unclassified_turn_alone_when_no_search_ran(mock_chat, question, answer, caplog):
    mock_chat.return_value = providers.ChatResponse(content=answer, tool_calls=None)

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        result = run_with_tools(
            "general", [{"role": "user", "content": question}],
            tools=[WEB_SEARCH_TOOL], force_search=True, correct_when_unsearched=False, language="es",
        )

    # the classifier abstained, so the premise behind the correction is not established (DEF-14)
    assert result.reply == answer
    assert mock_chat.call_count == 1
    assert "forced search missing" not in caplog.text
    assert "freshness: unclassified and unsearched" in caplog.text


@patch("core.conversation.freshness.classify")
@patch("core.conversation.providers.chat")
def test_handle_turn_corrects_only_a_verdict_the_classifier_confirmed(mock_chat, mock_classify):
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "verdict.db")
        init_db(db_path)
        user_id = create_user(db_path, "Rumpel", "es")
        session = Session(user_id=user_id, language="es", conversation_history=[{"role": "system", "content": "sys"}])
        mock_classify.return_value = "no verdict"
        mock_chat.return_value = providers.ChatResponse(content="Lo que recuerdo de ti es esto", tool_calls=None)

        reply = handle_turn(session, "¿qué recuerdas de mí?", "general", db_path)

    # the wiring is the fix: an unclassified turn is forced to search and never corrected (DEF-14)
    assert reply == "Lo que recuerdo de ti es esto"
    assert mock_chat.call_count == 1
    assert mock_chat.call_args_list[0][1]["tool_choice"] == FORCED_SEARCH


@patch("core.conversation.providers.chat")
def test_run_with_tools_asks_for_the_answer_without_the_value_it_could_not_verify(mock_chat, caplog):
    mock_chat.side_effect = [
        providers.ChatResponse(content="The meeting is tomorrow. El dólar hoy está a 4.100", tool_calls=None),
        providers.ChatResponse(content="The meeting is tomorrow. El dólar hoy está a 4.100", tool_calls=None),
        providers.ChatResponse(content="The meeting is tomorrow. No pude obtener la TRM de hoy", tool_calls=None),
    ]
    messages = [{"role": "user", "content": "traduce 'la reunión es mañana' y dime la TRM de hoy"}]

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        result = run_with_tools("general", messages, tools=[WEB_SEARCH_TOOL], force_search=True, language="es").reply

    # what the turn verified survives: only the value nothing backed is dropped, and the model drops it
    assert result == "The meeting is tomorrow. No pude obtener la TRM de hoy"
    assert "freshness: forced search missing, corrected" in caplog.text
    assert "freshness: forced search missing, answer without the value requested" in caplog.text


@pytest.mark.parametrize("language, notice", [
    ("es", "No pude obtener ese dato ahora"),
    ("en", "I could not get that value now"),
])
@patch("core.conversation.providers.chat")
def test_run_with_tools_withholds_only_after_the_rewrite_is_ignored_too(mock_chat, language, notice, caplog):
    mock_chat.return_value = providers.ChatResponse(content="The rate today is 4,100", tool_calls=None)

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        result = run_with_tools("general", [{"role": "user", "content": "what is the rate today?"}], tools=[WEB_SEARCH_TOOL], force_search=True, language=language).reply

    assert notice in result
    assert "4,100" not in result
    # search, rewrite, and only then the notice
    assert mock_chat.call_count == 3
    assert "freshness: forced search missing, withheld" in caplog.text


@patch("core.conversation.providers.chat")
def test_run_with_tools_names_what_the_turn_applied_when_it_withholds(mock_chat):
    remember = SimpleNamespace(id="call_1", function=SimpleNamespace(name="remember_fact", arguments='{"content": "se mudó a Medellín"}'))
    mock_chat.side_effect = [
        providers.ChatResponse(content=None, tool_calls=[remember]),
        providers.ChatResponse(content="Anotado. El dólar hoy está a 4.100", tool_calls=None),
        providers.ChatResponse(content="Anotado. El dólar hoy está a 4.100", tool_calls=None),
        providers.ChatResponse(content="Anotado. El dólar hoy está a 4.100", tool_calls=None),
    ]

    result = run_with_tools(
        "general",
        [{"role": "user", "content": "recuerda que me mudé a Medellín y dime la TRM de hoy"}],
        tools=[WEB_SEARCH_TOOL, REMEMBER_FACT_TOOL],
        extra_executors={"remember_fact": lambda content: "saved"},
        force_search=True,
        language="es",
    )

    # the code executed it, so the code states it: the notice never denies what already happened
    assert msg("fresh_value_withheld", "es") in result.reply
    assert msg("still_applied", "es", actions=msg("action_remember_fact", "es")) in result.reply
    # a withheld reply is still a turn that ran a tool: the record does not empty out with the answer
    assert result.tools_ran == ["remember_fact"]


@patch("core.conversation.web_fetch")
@patch("core.conversation.providers.chat")
def test_run_with_tools_accepts_a_page_read_as_the_outside_content_of_the_turn(mock_chat, mock_fetch):
    fetch_call = SimpleNamespace(id="call_1", function=SimpleNamespace(name="web_fetch", arguments='{"url": "https://example.com/trm"}'))
    mock_chat.side_effect = [
        providers.ChatResponse(content=None, tool_calls=[fetch_call]),
        providers.ChatResponse(content="La TRM de hoy es 3.116", tool_calls=None),
    ]
    mock_fetch.return_value = "TRM de hoy: 3.116"

    result = run_with_tools("general", [{"role": "user", "content": "¿la TRM de hoy? mira https://example.com/trm"}], tools=[WEB_SEARCH_TOOL, WEB_FETCH_TOOL], force_search=True, language="es").reply

    # the value was obtained this turn; that it came from a page and not from a search changes nothing
    assert result == "La TRM de hoy es 3.116"
    assert mock_chat.call_count == 2


@patch("core.conversation.web_fetch")
@patch("core.conversation.providers.chat")
def test_run_with_tools_does_not_take_a_failed_page_read_as_outside_content(mock_chat, mock_fetch):
    fetch_call = SimpleNamespace(id="call_1", function=SimpleNamespace(name="web_fetch", arguments='{"url": "https://example.com/trm"}'))
    mock_chat.side_effect = [
        providers.ChatResponse(content=None, tool_calls=[fetch_call]),
        providers.ChatResponse(content="La TRM de hoy es 4.100", tool_calls=None),
        providers.ChatResponse(content="La TRM de hoy es 4.100", tool_calls=None),
        providers.ChatResponse(content="La TRM de hoy es 4.100", tool_calls=None),
    ]
    # the reading failed: what comes back is a message about the failure, not the page
    mock_fetch.return_value = FailedFetch("Could not fetch example.com.")

    result = run_with_tools("general", [{"role": "user", "content": "¿la TRM de hoy? mira https://example.com/trm"}], tools=[WEB_SEARCH_TOOL, WEB_FETCH_TOOL], force_search=True, language="es").reply

    assert result == msg("fresh_value_withheld", "es")


@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_run_with_tools_lets_the_answer_through_when_the_search_ran_and_brought_nothing(mock_chat, mock_search, caplog):
    mock_chat.side_effect = [
        providers.ChatResponse(content=None, tool_calls=[_search_call("TRM hoy")]),
        providers.ChatResponse(content="No pude obtener la TRM de hoy; la de ayer fue 3.109", tool_calls=None),
    ]
    # every provider failed, or nothing exists: the tool ran and brought nothing back
    mock_search.return_value = ""

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        result = run_with_tools("general", [{"role": "user", "content": "¿a cuánto está el dólar hoy?"}], tools=[WEB_SEARCH_TOOL], force_search=True, language="es").reply

    # what the model says about the missing value is its own; the journal counts the turn
    assert result == "No pude obtener la TRM de hoy; la de ayer fue 3.109"
    assert mock_chat.call_count == 2
    assert "freshness: required search brought nothing" in caplog.text


@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_run_with_tools_counts_an_empty_required_search_once_per_turn(mock_chat, mock_search, caplog):
    mock_chat.side_effect = [
        providers.ChatResponse(content=None, tool_calls=[_search_call("TRM hoy")]),
        # an address nothing in the turn backs: the link cycle sends this answer back, the count must not repeat
        providers.ChatResponse(content="La TRM está en https://inventado.example/trm", tool_calls=None),
        providers.ChatResponse(content="No pude obtener la TRM de hoy", tool_calls=None),
    ]
    mock_search.return_value = ""

    with caplog.at_level(logging.INFO, logger="core.conversation"):
        run_with_tools("general", [{"role": "user", "content": "¿a cuánto está el dólar hoy?"}], tools=[WEB_SEARCH_TOOL], seen_urls=set(), force_search=True, language="es")

    assert caplog.text.count("freshness: required search brought nothing") == 1
