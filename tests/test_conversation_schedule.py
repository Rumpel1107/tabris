import contextlib
import json
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config
import pytest
from types import SimpleNamespace
from unittest.mock import patch

from core import providers
from core.conversation import handle_turn, run_with_tools, safe_handle_turn
from core.db import _connect
import core.schedule as schedule
from core.schedule import SCHEDULE_TASK_TOOL
from core.strings import msg
from core.onboarding import ResolvedLocation
from tests.test_schedule import ALL, NOW, OTHER_TEXTS, PILL, rows_of, setup_user

TEXTS = {"es": "llamar al banco", "en": "call the bank"}
CONFIRMATIONS = {
    "es": "⏰ Te recordaré «llamar al banco» el miércoles 2 de enero a las 09:00. Tienes 1 de 50 tareas activas.",
    "en": "⏰ I'll remind you of \"call the bank\" on Wednesday, January 2 at 09:00. You have 1 of 50 active tasks.",
}
WITHHELD = pytest.mark.real_verdict


def start(tmp_path, language, when="2030-01-02 09:00", then=None, calls=2, extra=None):
    """A user and a model that calls schedule_task once, then answers with `then` (a reply, or an exception)."""
    db, session = setup_user(tmp_path, language)
    session.conversation_history = [{"role": "system", "content": "sys"}]
    arguments = json.dumps({"text": TEXTS[language], "when": when, **(extra or {})})
    call = SimpleNamespace(id="c1", function=SimpleNamespace(name="schedule_task", arguments=arguments))
    return db, session, [providers.ChatResponse(content=None, tool_calls=[call] * calls)] + then


@pytest.mark.parametrize("language, done, fresh", [
    ("es", "Listo.", False), ("en", "Done.", False), ("es", "", False), ("en", "", False),
    pytest.param("es", "El dólar hoy está a 4.100", True, marks=WITHHELD),
    pytest.param("en", "The rate today is 4,100", True, marks=WITHHELD),
])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_a_turn_that_schedules_ends_with_the_codes_confirmation_once(mock_chat, mock_search, tmp_path, language, done, fresh):
    db, session, mock_chat.side_effect = start(tmp_path, language, then=[providers.ChatResponse(content=done, tool_calls=None)] * 4)

    with patch("core.freshness.classify", return_value="fresh" if fresh else "stable"):
        reply = handle_turn(session, TEXTS[language], "general", db)

    assert reply.count(CONFIRMATIONS[language]) == 1 and reply.endswith(CONFIRMATIONS[language])
    assert fresh or reply == (done + "\n\n" if done else "") + CONFIRMATIONS[language]
    assert not fresh or (reply.startswith(msg("fresh_value_withheld", language)) and msg("action_schedule_task", language) in reply)
    (row,) = rows_of(db)
    assert (row["channel"], row["key"], row["due_at"]) == ("discord", "key-1", "2030-01-02 14:00:00")
    with contextlib.closing(_connect(db)) as conn:
        stored = conn.execute("SELECT content FROM messages WHERE user_id=? AND role='assistant' ORDER BY id DESC", (session.user_id,)).fetchone()[0]
    assert stored == reply
    (offered,) = [tool for tool in mock_chat.call_args_list[0].kwargs["tools"] if tool["function"]["name"] == "schedule_task"]
    assert "local time" in offered["function"]["description"] and "YYYY-MM-DD HH:MM" in offered["function"]["description"]


@pytest.mark.parametrize("language, when, applied, rows", [
    ("es", "2030-01-02 09:00", ["schedule_task"], 1), ("en", "2030-01-02 09:00", ["schedule_task"], 1),
    ("es", "mañana", [], 0), ("en", "tomorrow", [], 0),
])
@patch("core.conversation.providers.chat")
def test_a_failed_or_withheld_turn_names_only_a_task_really_stored(mock_chat, tmp_path, language, when, applied, rows):
    db, session, mock_chat.side_effect = start(tmp_path, language, when, [providers.ChatResponse(content="Listo.", tool_calls=None)], calls=1)
    executor = lambda text, when: schedule.schedule_reminder(db, session, "America/Lima", {}, text, when)

    result = run_with_tools("general", [{"role": "user", "content": "x"}], tools=[SCHEDULE_TASK_TOOL], extra_executors={"schedule_task": executor}, language=language)

    assert result.applied == applied
    assert len(rows_of(db)) == rows


@pytest.mark.parametrize("language", ["es", "en"])
@patch("core.conversation.providers.chat")
def test_a_turn_that_fails_after_storing_names_the_task_without_a_confirmation(mock_chat, tmp_path, language):
    db, session, mock_chat.side_effect = start(tmp_path, language, then=[providers.EmptyReply("x")])

    reply = safe_handle_turn(session, TEXTS[language], "general", db)

    notice = msg("no_answer", language, agent=config.AGENT_NAME)
    assert reply == f"{notice} " + msg("still_applied", language, actions=msg("action_schedule_task", language))
    assert len(rows_of(db)) == 1


REPEATED = {
    "es": "⏰ Te recordaré «tomar la pastilla» todos los días a las 08:00, del miércoles 2 al viernes 11 de enero. Tienes 1 de 50 tareas activas.",
    "en": "⏰ I'll remind you of \"take the pill\" every day at 08:00, from Wednesday, January 2 to Friday, January 11. You have 1 of 50 active tasks.",
}


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("repeating", [True, False])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_a_turn_that_schedules_a_repeating_reminder_ends_with_its_confirmation(mock_chat, mock_search, tmp_path, language, repeating):
    extra = {"text": PILL[language], "days": ALL, "times": 10} if repeating else {"days": None, "until": None, "times": None}
    when, confirmation = ("2030-01-02 08:00", REPEATED[language]) if repeating else ("2030-01-02 09:00", CONFIRMATIONS[language])
    db, session, mock_chat.side_effect = start(tmp_path, language, when, [providers.ChatResponse(content="Listo.", tool_calls=None)] * 4, extra=extra)

    with patch("core.freshness.classify", return_value="stable"):
        reply = handle_turn(session, PILL[language] if repeating else TEXTS[language], "general", db)

    (row,) = rows_of(db)
    assert reply.count(confirmation) == 1 and reply.endswith(confirmation)
    assert (row["days"], row["until_date"], row["times"]) == ((",".join(ALL), None, 10) if repeating else (None, None, None))
    results = [m["content"] for m in mock_chat.call_args_list[-1].args[1] if m.get("role") == "tool"]
    assert not repeating or results[1].startswith("Already scheduled as task [")
    (offered,) = [tool for tool in mock_chat.call_args_list[0].kwargs["tools"] if tool["function"]["name"] == "schedule_task"]
    properties = offered["function"]["parameters"]["properties"]
    assert (properties["days"]["type"], properties["days"]["items"]["enum"], properties["until"]["type"], properties["times"]["type"]) == ("array", ALL, "string", "integer")
    assert offered["function"]["parameters"]["required"] == ["text", "when"]


RENT = {"es": "pagar el arriendo", "en": "pay the rent"}
RENTED = {
    "es": "⏰ Te recordaré «pagar el arriendo» el jueves 3 de enero a las 09:00. Tienes 3 de 50 tareas activas.",
    "en": "⏰ I'll remind you of \"pay the rent\" on Thursday, January 3 at 09:00. You have 3 of 50 active tasks.",
}


def tool_call(name, **arguments):
    return SimpleNamespace(id=f"c-{name}", function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("case, ambiguous", [("resolved", False), ("guard-ambiguous", True), ("same-turn", False)])
@patch("core.conversation.resolve_location")
@patch("core.conversation.providers.chat")
def test_changing_city_recomputes_the_users_active_tasks_in_the_new_zone(mock_chat, mock_resolve, tmp_path, language, case, ambiguous):
    db, session = setup_user(tmp_path, language)
    session.conversation_history = [{"role": "system", "content": "sys"}]
    for text, rule in ((TEXTS[language], {}), (PILL[language], {"days": ALL})):
        schedule.schedule_reminder(db, session, "America/Lima", {}, text, "2026-12-16 08:00" if rule else "2026-12-16 09:00", now=NOW, **rule)
    schedule.schedule_reminder(db, session, "America/Lima", {}, OTHER_TEXTS[language], "2026-12-16 09:00", now=NOW)
    with contextlib.closing(_connect(db)) as conn:
        conn.execute("UPDATE scheduled_tasks SET state='done' WHERE text=?", (OTHER_TEXTS[language],))
        conn.commit()
    _, other = setup_user(tmp_path, language, name="Ivan", key="key-2")
    schedule.schedule_reminder(db, other, "America/Lima", {}, TEXTS[language], "2026-12-16 09:00", now=NOW)
    before = rows_of(db)
    mock_resolve.return_value = ResolvedLocation(city="Berlin", timezone="" if ambiguous else "Europe/Berlin", ambiguous=ambiguous)
    calls = [[tool_call("update_profile", city="Berlin" if ambiguous else "Berlín")]]
    if case == "same-turn":
        calls.append([tool_call("schedule_task", text=RENT[language], when="2030-01-03 09:00")])
    mock_chat.side_effect = [providers.ChatResponse(content=None, tool_calls=c) for c in calls] + [providers.ChatResponse(content="Listo.", tool_calls=None)]

    reply = handle_turn(session, "me mudé", "general", db)

    after = rows_of(db)
    dues = [row["due_at"] for row in after]
    assert [r for r in after if r["id"] in (3, 4)] == [r for r in before if r["id"] in (3, 4)]
    assert dues[:2] == (["2026-12-16 14:00:00", "2026-12-16 13:00:00"] if ambiguous else ["2026-12-16 08:00:00", "2026-12-16 07:00:00"])
    assert case != "same-turn" or (after[-1]["due_at"] == "2030-01-03 08:00:00" and reply.endswith(RENTED[language]))
