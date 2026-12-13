import json
import logging
import os
import sys
from unittest.mock import patch

import pytest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config
from core import providers
from core import conversation
from core.conversation import handle_turn, LINK_CORRECTION, safe_handle_turn
from core.db import get_messages, save_fact
from core.strings import msg
from tests.test_conversation import _answer, _reply_session, MISSING
from tests.test_conversation_tools import _list_facts_call, INVENTED_LINK
from types import SimpleNamespace

ASK = {"es": "¿qué recuerdas de mí?", "en": "what do you remember about me?"}
FACT = {"es": "vive en New York", "en": "lives in New York"}
PLAIN = {"es": "Esto es lo que sé.", "en": "This is what I know."}
MARKED = {"es": "Esto tengo guardado:\n{{FACTS}}", "en": "Here is what I keep:\n{{FACTS}}"}
LISTS = providers.ChatResponse(content=None, tool_calls=[_list_facts_call()])
BOTH_LANGUAGES = pytest.mark.parametrize("language", ["es", "en"])


def _turn(tmp_path, language, responses, fact=True):
    """One list_facts turn through handle_turn, the model scripted by responses."""
    db_path, user_id, session = _reply_session(tmp_path, language)
    fact_id = save_fact(db_path, user_id, FACT[language]) if fact else None
    with patch("core.conversation.providers.chat", side_effect=responses) as mock_chat:
        reply = handle_turn(session, ASK[language], "general", db_path)
    return reply, mock_chat, f"- [{fact_id}] {FACT[language]}", (db_path, user_id)


@BOTH_LANGUAGES
def test_a_list_that_arrives_without_the_marker_is_asked_for_once_more(tmp_path, language):
    reply, mock_chat, block, _ = _turn(tmp_path, language, [LISTS, _answer(PLAIN[language]), _answer(MARKED[language])])

    assert reply == MARKED[language].replace("{{FACTS}}", block)
    assert mock_chat.call_count == 3
    assert mock_chat.call_args_list[2][0][1][-2:] == [
        {"role": "assistant", "content": PLAIN[language]},
        {"role": "system", "content": conversation.FACTS_MARKER_CORRECTION},
    ]


@BOTH_LANGUAGES
@pytest.mark.parametrize("journal", ["corrected", "block placed by the code"])
def test_the_journal_says_the_marker_was_missed_and_carries_no_conversation(tmp_path, caplog, language, journal):
    with caplog.at_level(logging.INFO, logger="core.conversation"):
        _turn(tmp_path, language, [LISTS, _answer(PLAIN[language]), _answer(PLAIN[language])])

    assert f"facts: list_facts ran, no marker, {journal}" in caplog.text
    assert FACT[language] not in caplog.text and PLAIN[language] not in caplog.text


@BOTH_LANGUAGES
def test_the_journal_names_what_was_read_outside_when_the_code_places_the_block(tmp_path, caplog, language):
    query = {"es": "gatos", "en": "cats"}[language]
    both = providers.ChatResponse(content=None, tool_calls=[
        SimpleNamespace(id="s1", function=SimpleNamespace(name="search_conversation", arguments=json.dumps({"query": query}))),
        _list_facts_call(),
    ])
    with caplog.at_level(logging.INFO, logger="core.conversation"):
        _turn(tmp_path, language, [both, _answer(PLAIN[language]), _answer(PLAIN[language])])

    assert "facts: list_facts ran, no marker, block placed by the code, after search_conversation" in caplog.text


@pytest.mark.parametrize("language, first, last", [
    ("es", "Esto es lo que sé.", "Si quieres que olvide alguno, dime el número."),
    ("en", "This is what I know.", "Tell me the number if you want one forgotten."),
])
@pytest.mark.parametrize("shape", ["two-paragraphs", "one-paragraph"])
def test_a_second_miss_has_the_code_place_the_block_where_the_marker_belonged(tmp_path, language, first, last, shape):
    single = {"es": "Esa es la lista completa. Si quieres que olvide o corrija alguno, dime el número.",
              "en": "That is the whole list. Tell me the number if you want one forgotten or corrected."}[language]
    text = f"{first}\n\n{last}" if shape == "two-paragraphs" else single
    reply, mock_chat, block, (db_path, user_id) = _turn(tmp_path, language, [LISTS, _answer(text), _answer(text)])

    expected = f"{first}\n\n{block}\n\n{last}" if shape == "two-paragraphs" else f"{block}\n\n{text}"
    assert reply == expected
    assert mock_chat.call_count == 3
    assert get_messages(db_path, user_id)[-1]["content"] == expected


@BOTH_LANGUAGES
def test_a_reply_that_cleaning_empties_gets_the_block_alone(tmp_path, language):
    reply, _, block, _ = _turn(tmp_path, language, [LISTS, _answer(MISSING), _answer(MISSING)])

    assert reply == block


@BOTH_LANGUAGES
def test_the_corrected_reply_passes_the_link_check_again(tmp_path, language):
    linked = MARKED[language] + f"\n\n{INVENTED_LINK}"
    reply, mock_chat, block, _ = _turn(tmp_path, language, [LISTS, _answer(PLAIN[language]), _answer(linked), _answer(MARKED[language])])

    assert mock_chat.call_count == 4
    last = mock_chat.call_args_list[3][0][1][-1]
    assert last["role"] == "system" and last["content"].startswith(LINK_CORRECTION[:30])
    assert block in reply and INVENTED_LINK not in reply


@BOTH_LANGUAGES
def test_a_withheld_reply_is_neither_sent_back_nor_given_the_block(tmp_path, caplog, language):
    db_path, user_id, session = _reply_session(tmp_path, language)
    save_fact(db_path, user_id, FACT[language])
    responses = [LISTS] + [_answer(PLAIN[language])] * 3
    with patch("core.conversation.freshness.classify", return_value="fresh"), \
            patch("core.conversation.providers.chat", side_effect=responses) as mock_chat, \
            caplog.at_level(logging.INFO, logger="core.conversation"):
        reply = handle_turn(session, ASK[language], "general", db_path)

    assert reply == msg("fresh_value_withheld", language)
    assert FACT[language] not in reply
    assert not any(conversation.FACTS_MARKER_CORRECTION in str(call[0][1]) for call in mock_chat.call_args_list)
    assert "facts: list_facts ran, reply written by the code, no list placed" in caplog.text
    assert "no marker" not in caplog.text


@BOTH_LANGUAGES
def test_the_no_sources_notice_is_not_given_the_block(tmp_path, caplog, language):
    with patch("config.MAX_LINK_CORRECTIONS", 0), caplog.at_level(logging.INFO, logger="core.conversation"):
        reply, mock_chat, _, _ = _turn(tmp_path, language, [LISTS, _answer(INVENTED_LINK), _answer(INVENTED_LINK)])

    assert reply == msg("no_confirmed_sources", language)
    assert FACT[language] not in reply
    assert "reply written by the code, no list placed" in caplog.text


@BOTH_LANGUAGES
def test_no_correction_is_asked_on_the_last_round(tmp_path, caplog, language):
    text = {"es": "Esa es la lista completa. Dime si falta algo.", "en": "That is the whole list. Tell me if anything is missing."}[language]
    with patch("config.MAX_TOOL_ROUNDS", 2), caplog.at_level(logging.INFO, logger="core.conversation"):
        reply, mock_chat, block, _ = _turn(tmp_path, language, [LISTS, _answer(text)])

    assert mock_chat.call_count == 2
    assert "corrected" not in caplog.text
    assert reply == f"{block}\n\n{text}"


@BOTH_LANGUAGES
def test_a_failed_second_request_ends_the_turn_as_the_other_cycles_do(tmp_path, language):
    db_path, user_id, session = _reply_session(tmp_path, language)
    remember = SimpleNamespace(id="m1", function=SimpleNamespace(name="remember_fact", arguments=json.dumps({"content": FACT[language]})))
    responses = [providers.ChatResponse(content=None, tool_calls=[remember, _list_facts_call()]),
                 _answer(PLAIN[language]), providers.EmptyReply("every link answered empty")]
    with patch("core.conversation.providers.chat", side_effect=responses):
        reply = safe_handle_turn(session, ASK[language], "general", db_path)

    applied = msg("still_applied", language, actions=msg("action_remember_fact", language))
    assert reply == msg("no_answer", language, agent=config.AGENT_NAME) + " " + applied
