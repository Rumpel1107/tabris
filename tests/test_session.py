import unicodedata

import pytest
from hypothesis import assume, given, strategies as st

import core.session as session_module
from core.session import get_or_create_session

def test_creates_new_session_with_defaults():
    sessions = {}
    session = get_or_create_session(sessions, "cli", "abc", user_id=1, language="es")
    assert session.user_id == 1
    assert session.language == "es"
    assert session.conversation_history == []
    assert session.exchange_count == 0
    assert session.last_analyzed_index == 0


def test_creates_session_for_unknown_person():
    sessions = {}
    session = get_or_create_session(sessions, "discord", "xyz")
    assert session.user_id is None
    assert session.language == "en"
    assert session.onboarding_step is None
    assert session.channel == "discord"
    assert session.key == "xyz"


def test_returns_same_session_for_same_key():
    sessions = {}
    first = get_or_create_session(sessions, "cli", "abc", user_id=1, language="es")
    first.conversation_history.append({"role": "user", "content": "hola"})
    second = get_or_create_session(sessions, "cli", "abc", user_id=1, language="es")
    assert second is first
    assert second.conversation_history == [{"role": "user", "content": "hola"}]


NAMES = [
    "Pídele a Tabris un mensaje motivador", "Ask Tabris for a motivating message", "ASK TABRIS FOR A POEM",
    "tabris", "Recordar a Tabris.", "Tabris's poem",
]
NAMELESS = ["", "   ", "Tabrisito", "llamar al banco", "call the bank", "Tabri s"]
OFFERS = [
    "¿Te pongo «Pídele a Tabris un mensaje motivador»?", "PÍDELE A TABRIS UN POEMA", "Pídele a Tabris un poema",
    "Shall I set \"Ask Tabris for a poem\"?", "ask Tabris", "Pídele a\nTabris", "Ask Tabris",
]
NO_OFFERS = [
    "", "Pidele a Tabris un poema", "Tabris can't write it yet", "I asked Tabris", "Your task Tabris",
    "Pídele a Tabrisito", "Ask Tab ris", "Ask​Tabris",
]


@pytest.mark.parametrize("function, text, expected", [
    *[("names_agent", text, True) for text in NAMES], *[("names_agent", text, False) for text in NAMELESS],
    *[("offers_reminder", text, True) for text in OFFERS], *[("offers_reminder", text, False) for text in NO_OFFERS],
])
def test_the_agents_name_and_an_offer_are_told_apart_on_examples(function, text, expected):
    assert getattr(session_module, function)(text) is expected


@given(st.text(), st.text())
def test_a_text_names_the_agent_and_a_reply_offers_it_for_any_surroundings(a, b):
    assert session_module.names_agent(a + " Tabris " + b) is True
    assert session_module.offers_reminder(a + " ask TABRIS " + b) is True


@given(st.text())
def test_a_text_without_the_name_neither_names_it_nor_offers_it(text):
    assume("tabris" not in unicodedata.normalize("NFC", text).casefold())
    assert session_module.names_agent(text) is False
    assert session_module.offers_reminder(text) is False


def test_different_keys_get_different_sessions():
    sessions = {}
    cli_session = get_or_create_session(sessions, "cli", "abc", user_id=1, language="es")
    telegram_session = get_or_create_session(sessions, "telegram", "xyz", user_id=2, language="en")
    assert cli_session is not telegram_session
    cli_session.exchange_count = 3
    assert telegram_session.exchange_count == 0


@pytest.mark.parametrize("text, words", [
    ("Pídele a Tabris un poema", "¿Te pongo «Pídele a Tabris un mensaje motivador»?"),
    ("Ask Tabris for a poem", "Shall I set \"Ask Tabris for a poem\"?"),
])
def test_a_stored_reminder_naming_the_agent_silences_its_turns_words_only(text, words):
    session = session_module.Session()
    session_module.open_offer_turn(session)
    session_module.note_stored(session, text)
    session_module.note_stored(session, "call the bank")
    session_module.close_offer_turn(session, words)
    assert session.offer_made is False

    session_module.open_offer_turn(session)
    assert session.stored_naming_agent is False
    session_module.close_offer_turn(session, words)
    assert session.offer_made is True
