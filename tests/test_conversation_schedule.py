import contextlib
import json
import logging
import os
import sys
import time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import config
import pytest
from types import SimpleNamespace
from unittest.mock import patch

from core import providers
from core.conversation import handle_turn, run_with_tools, safe_handle_turn, undo_last_turn
from core.db import _connect, save_fact
import core.schedule as schedule
from core.schedule import SCHEDULE_TASK_TOOL
from core.strings import msg
from core.onboarding import ResolvedLocation
from core.prompt import fence_tool_output
from tests.test_conversation_facts_net import LISTS, MARKED
from tests.test_conversation_tools import INVENTED_LINK
from tests.test_schedule_interval import NOT_OFFERED, OFFER
from tests.test_schedule import ALL, NOW, OTHER_TEXTS, PILL, WEEK, rows_of, setup_user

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
    assert [properties[name]["type"] for name in ("every_minutes", "window_end", "for_days")] == ["integer", "string", "integer"]
    assert list(properties) == ["text", "when", "days", "every_minutes", "window_end", "for_days", "until", "times"]


WATER = {"es": "Tomar agua", "en": "drink water"}
INTERVALS = {
    "es": "⏰ Te recordaré «Tomar agua» de lunes a viernes, cada 45 minutos de 09:00 a 19:30, del miércoles 2 al martes 15 de enero. Tienes 1 de 50 tareas activas.",
    "en": "⏰ I'll remind you of \"drink water\" Monday to Friday, every 45 minutes from 09:00 to 19:30, from Wednesday, January 2 to Tuesday, January 15. You have 1 of 50 active tasks.",
}


@pytest.mark.parametrize("language", ["es", "en"])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_a_turn_that_schedules_an_interval_reminder_ends_with_its_confirmation_once(mock_chat, mock_search, tmp_path, language):
    extra = {"text": WATER[language], "days": WEEK, "every_minutes": 45, "window_end": "20:00", "for_days": 14}
    db, session, mock_chat.side_effect = start(tmp_path, language, "2030-01-02 09:00", [providers.ChatResponse(content="Listo.", tool_calls=None)] * 4, extra=extra)

    with patch("core.freshness.classify", return_value="stable"):
        reply = handle_turn(session, WATER[language], "general", db)

    (row,) = rows_of(db)
    assert reply.count(INTERVALS[language]) == 1 and reply.endswith(INTERVALS[language])
    results = [m["content"] for m in mock_chat.call_args_list[-1].args[1] if m.get("role") == "tool"]
    assert results[1].startswith("Already scheduled as task [")
    assert (row["every_minutes"], row["window_start"], row["window_end"]) == (45, "09:00", "19:30")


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


DONE = {"es": ("Listo, cancelada.", "El dólar hoy está a 4.100"), "en": ("Done, cancelled.", "The rate today is 4,100")}


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("case", ["plain", "city", pytest.param("withheld", marks=WITHHELD)])
@patch("core.conversation.resolve_location")
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_a_turn_lists_then_cancels_and_a_withheld_reply_names_the_cancel(mock_chat, mock_search, mock_resolve, tmp_path, language, case):
    db, session = setup_user(tmp_path, language)
    session.conversation_history = [{"role": "system", "content": "sys"}]
    schedule.schedule_reminder(db, session, "America/Lima", {}, TEXTS[language], "2030-01-02 09:00")
    (task,) = rows_of(db)
    mock_resolve.return_value = ResolvedLocation(city="Berlin", timezone="Europe/Berlin", ambiguous=False)
    calls = [tool_call("update_profile", city="Berlín")] * (case == "city") + [tool_call("list_tasks"), tool_call("cancel_task", task_id=task["id"])]
    answer = DONE[language][case == "withheld"]
    mock_chat.side_effect = [providers.ChatResponse(content=None, tool_calls=[c]) for c in calls] + [providers.ChatResponse(content=answer, tool_calls=None)] * 4

    with patch("core.freshness.classify", return_value="fresh" if case == "withheld" else "stable"):
        reply = handle_turn(session, TEXTS[language], "general", db)

    zone = "Europe/Berlin" if case == "city" else "America/Lima"
    listing = f"Active tasks: 1 of 50. Times are the user's local time ({zone}).\n[{task['id']}] {TEXTS[language]} — next: 2030-01-02 09:00 Wednesday; once"
    assert rows_of(db)[0]["state"] == "done"
    assert fence_tool_output(listing) in [m["content"] for m in mock_chat.call_args_list[-1].args[1] if m.get("role") == "tool"]
    notice = msg("fresh_value_withheld", language)
    assert (reply.startswith(notice) and msg("action_cancel_task", language) in reply) if case == "withheld" else (reply == answer and notice not in reply)


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("whose, applied, states", [("own", ["cancel_task"], ["done", "active"]), ("other", [], ["active", "active"])])
@patch("core.conversation.providers.chat")
def test_only_a_cancel_that_happened_is_named_applied(mock_chat, tmp_path, language, whose, applied, states):
    db, session = setup_user(tmp_path, language)
    _, other = setup_user(tmp_path, language, name="Ivan", key="key-2")
    for user in (session, other):
        schedule.schedule_reminder(db, user, "America/Lima", {}, TEXTS[language], "2030-01-02 09:00")
    target = rows_of(db)[whose == "other"]["id"]
    mock_chat.side_effect = [providers.ChatResponse(content=None, tool_calls=[call]) for call in (tool_call("list_tasks"), tool_call("cancel_task", task_id=target))] + [providers.ChatResponse(content="Listo.", tool_calls=None)]
    executors = {
        "list_tasks": lambda: schedule.list_tasks(db, session.user_id, "America/Lima"),
        "cancel_task": lambda task_id: schedule.cancel_task(db, session.user_id, task_id),
    }

    result = run_with_tools("general", [{"role": "user", "content": "x"}], tools=[schedule.LIST_TASKS_TOOL, schedule.CANCEL_TASK_TOOL], extra_executors=executors, language=language)

    assert result.applied == applied
    assert [row["state"] for row in rows_of(db)] == states


@pytest.mark.parametrize("language", ["es", "en"])
@patch("core.conversation.providers.chat")
def test_a_schedule_task_asked_again_stores_nothing_and_is_not_named_applied(mock_chat, tmp_path, language):
    db, session, mock_chat.side_effect = start(tmp_path, language, then=[providers.ChatResponse(content="Listo.", tool_calls=None)], calls=1)
    again = {"schedule_task": lambda text, when: schedule.schedule_reminder(db, session, "America/Lima", {}, text, when)}
    again["schedule_task"](TEXTS[language], "2030-01-02 09:00")

    result = run_with_tools("general", [{"role": "user", "content": "again"}], tools=[SCHEDULE_TASK_TOOL], extra_executors=again, language=language)

    assert result.applied == []
    (tool_result,) = [m["content"] for m in mock_chat.call_args_list[-1].args[1] if m.get("role") == "tool"]
    assert schedule.ALREADY_SCHEDULED in tool_result
    assert len(rows_of(db)) == 1


DATES = {"es": ("miércoles 2 de enero", "jueves 3 de enero"), "en": ("Wednesday, January 2", "Thursday, January 3")}
RECOUNT = {
    "cancel-new": ([("schedule_task", TEXTS, "2030-01-02 09:00"), ("schedule_task", RENT, "2030-01-03 09:00"), ("cancel_task", None, 1)], ["done", "active"], [(RENT, 1, 1)]),
    "two": ([("schedule_task", TEXTS, "2030-01-02 09:00"), ("schedule_task", RENT, "2030-01-03 09:00")], ["active", "active"], [(TEXTS, 0, 2), (RENT, 1, 2)]),
    "cancel-empty": ([("schedule_task", TEXTS, "2030-01-02 09:00"), ("cancel_task", None, 1)], ["done"], []),
    "cancel-older": ([("schedule_task", RENT, "2030-01-03 09:00"), ("cancel_task", None, 1)], ["done", "active"], [(RENT, 1, 1)]),
}


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("case", list(RECOUNT))
@patch("core.conversation.providers.chat")
def test_every_confirmation_carries_the_active_count_at_the_turns_end_and_a_cancelled_task_has_none(mock_chat, tmp_path, language, case):
    db, session = setup_user(tmp_path, language)
    session.conversation_history = [{"role": "system", "content": "sys"}]
    if case == "cancel-older":
        schedule.schedule_reminder(db, session, "America/Lima", {}, OTHER_TEXTS[language], "2030-01-05 09:00")
    calls, states, kept = RECOUNT[case]
    answer = "" if case == "cancel-empty" else DONE[language][0]
    calls = [tool_call(name, **({"task_id": when} if name == "cancel_task" else {"text": texts[language], "when": when})) for name, texts, when in calls]
    mock_chat.side_effect = [providers.ChatResponse(content=None, tool_calls=[c]) for c in calls] + [providers.ChatResponse(content=answer, tool_calls=None)] * 4

    with patch("core.freshness.classify", return_value="stable"):
        reply = safe_handle_turn(session, "x", "general", db)

    confirmations = [msg("task_once_confirmation", language, text=texts[language], date=DATES[language][day], time="09:00", count=count, limit=50) for texts, day, count in kept]
    actions = ", ".join(msg(f"action_{name}", language) for name in ("schedule_task", "cancel_task"))
    expected = msg("no_answer", language, agent=config.AGENT_NAME) + " " + msg("still_applied", language, actions=actions) if case == "cancel-empty" else "\n\n".join([answer, *confirmations])
    assert reply == expected
    assert [row["state"] for row in rows_of(db)] == states
    assert case == "two" or TEXTS[language] not in reply


POEM = {"es": "Pídele a Tabris un poema", "en": "Ask Tabris for a poem"}
PLAN = {
    "es": "los lunes, miércoles y viernes a las 7:00 escríbeme un mensaje motivador sobre mi proyecto",
    "en": "on Mondays, Wednesdays and Fridays at 7:00 write me a motivating message about my project",
}
ASKED = {"es": "¿Te pongo un recordatorio?", "en": "Shall I set a reminder?"}
SHALL = {"es": "¿Lo pongo?", "en": "Shall I?"}
WORDS = {
    "es": "Puedo ponerte un recordatorio: «Pídele a Tabris un mensaje motivador». ¿Lo pongo?",
    "en": "I can set a reminder: \"Ask Tabris for a motivating message\". Shall I?",
}
THANKS = {"es": "De nada.", "en": "You're welcome."}
FINISHED = {"es": "Listo.", "en": "Done."}
YES = {"es": "sí", "en": "yes"}
YES_AT_8 = {"es": "sí, pero a las 8", "en": "yes, but at 8"}
FAILED = {
    "es": "Tabris: Ocurrió un error al procesar tu mensaje. Por favor intenta de nuevo.",
    "en": "Tabris: An error occurred while processing your message. Please try again.",
}
NOTHING = {"es": "Tabris: No pude responder esta vez. Inténtalo de nuevo.", "en": "Tabris: I could not answer this time. Please try again."}


def call(text, when="2030-01-07 07:00"):
    return tool_call("schedule_task", text=text, when=when, days=["mon", "wed", "fri"])


def calls(*made):
    return providers.ChatResponse(content=None, tool_calls=list(made))


def says(text):
    return providers.ChatResponse(content=text, tool_calls=None)


def run_turn(mock_chat, session, db, user, *responses, enter=handle_turn):
    """Run one turn on scripted model responses: its reply, and the tool messages the model received."""
    mock_chat.side_effect = list(responses)
    reply = enter(session, user, "general", db)
    return reply, [m["content"] for m in mock_chat.call_args_list[-1].args[1] if m.get("role") == "tool"]


def fenced(tmp_path, language):
    """A user whose history starts as a real turn's does."""
    db, session = setup_user(tmp_path, language)
    session.conversation_history = [{"role": "system", "content": "sys"}]
    return db, session


@pytest.mark.parametrize("language", ["es", "en"])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_a_reminder_naming_the_agent_is_refused_until_the_user_answers_its_offer(mock_chat, mock_search, tmp_path, caplog, language):
    caplog.set_level(logging.INFO)
    db, session = fenced(tmp_path, language)
    offer = OFFER[language]

    reply, tools = run_turn(mock_chat, session, db, PLAN[language], calls(call(offer)), calls(call(offer)), says(ASKED[language]))

    assert (reply, tools, rows_of(db)) == (ASKED[language], [NOT_OFFERED] * 2, [])
    assert caplog.text.count("refused, not_offered") == 2
    later = "2030-01-07 08:00"
    reply, tools = run_turn(mock_chat, session, db, YES_AT_8[language], calls(call(offer, later), call(POEM[language], later)), says(FINISHED[language]))
    assert NOT_OFFERED not in tools
    assert [(row["text"], row["local_time"], row["days"]) for row in rows_of(db)] == [(offer, "08:00", "mon,wed,fri"), (POEM[language], "08:00", "mon,wed,fri")]
    assert session.offer_made is False


SUSPENDED = {"es": "Hola. Tu cuenta se encuentra suspendida", "en": "Hello. Your account is suspended"}


def set_deactivated(db, user_id, value):
    with contextlib.closing(_connect(db)) as conn:
        conn.execute("UPDATE users SET deactivated_at=? WHERE id=?", (value, user_id))
        conn.commit()


def in_the_gap(mock_chat, session, db, language, gap):
    """Run the message between an offer and its yes that the gap names, and check what it answers."""
    if gap == "thanks":
        run_turn(mock_chat, session, db, "gracias", says(THANKS[language]))
        return
    before = mock_chat.call_count
    if gap == "too long":
        reply = run_turn(mock_chat, session, db, "x" * (config.MESSAGE_MAX_CHARS + 1), enter=safe_handle_turn)[0]
        assert reply == msg("message_too_long", language, limit=config.MESSAGE_MAX_CHARS)
    elif gap == "rate limited":
        session.rate_tokens, session.rate_last_refill = 0.0, time.time()
        assert run_turn(mock_chat, session, db, "gracias", enter=safe_handle_turn)[0] == msg("rate_limited", language)
    elif gap == "suspended":
        set_deactivated(db, session.user_id, "2026-08-01 10:00:00")
        assert run_turn(mock_chat, session, db, "gracias", enter=safe_handle_turn)[0].startswith(SUSPENDED[language])
        set_deactivated(db, session.user_id, None)
    elif gap == "failed early":
        with patch("core.conversation.select_facts", side_effect=RuntimeError("boom")):
            assert safe_handle_turn(session, "gracias", "general", db, persona="p") == FAILED[language]
    assert mock_chat.call_count == before


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("opener, gap", [
    ("words", None), ("words", "thanks"), ("refused", "thanks"),
    ("words", "too long"), ("refused", "rate limited"), ("words", "suspended"), ("words", "failed early"),
])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_an_offer_is_remembered_for_the_next_turn_only(mock_chat, mock_search, tmp_path, language, opener, gap):
    db, session = fenced(tmp_path, language)
    offer = OFFER[language]
    first = [calls(call(offer)), says(SHALL[language])] if opener == "refused" else [says(WORDS[language])]
    _, tools = run_turn(mock_chat, session, db, PLAN[language], *first)
    assert tools == ([NOT_OFFERED] if opener == "refused" else [])
    if gap:
        in_the_gap(mock_chat, session, db, language, gap)

    enter = handle_turn if gap else safe_handle_turn
    _, tools = run_turn(mock_chat, session, db, YES[language], calls(call(offer)), says(FINISHED[language]), enter=enter)

    assert (tools == [NOT_OFFERED], [row["text"] for row in rows_of(db)], session.offer_made) == ((True, [], True) if gap else (False, [offer], False))


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("case", ["stored", "asked again", "facts", "user words", "raised", "empty", "undone"])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_nothing_but_the_models_words_or_a_refused_call_opens_an_offer(mock_chat, mock_search, tmp_path, language, case):
    db, session = fenced(tmp_path, language)
    offer, enter, user = OFFER[language], handle_turn, PLAN[language]
    if case in ("stored", "asked again"):
        if case == "asked again":
            session.offer_answered = True
            schedule.schedule_reminder(db, session, "America/Lima", {}, POEM[language], "2030-01-07 07:00", ["mon", "wed", "fri"])
        run_turn(mock_chat, session, db, user, says(WORDS[language]))
        reply, _ = run_turn(mock_chat, session, db, YES[language], calls(call(POEM[language])), says(WORDS[language]))
        assert POEM[language] in reply and WORDS[language] in reply
    elif case == "facts":
        save_fact(db, session.user_id, POEM[language])
        reply, _ = run_turn(mock_chat, session, db, user, LISTS, says(MARKED[language]))
        assert POEM[language] in reply
    elif case == "user words":
        user = POEM[language] + (" cada lunes" if language == "es" else " every Monday")
    elif case in ("raised", "empty"):
        enter = safe_handle_turn
        ending = [RuntimeError("boom")] if case == "raised" else [says("")] * 3
        reply, tools = run_turn(mock_chat, session, db, user, calls(call(offer)), *ending, enter=enter)
        assert (reply, tools) == ((FAILED if case == "raised" else NOTHING)[language], [NOT_OFFERED])
    elif case == "undone":
        _, tools = run_turn(mock_chat, session, db, user, calls(call(offer)), says(SHALL[language]))
        assert tools == [NOT_OFFERED]
        undo_last_turn(session, db)

    _, tools = run_turn(mock_chat, session, db, user, calls(call(offer)), says(FINISHED[language]), enter=enter)

    assert tools == [NOT_OFFERED]
    assert [row["text"] for row in rows_of(db)] == ([POEM[language]] if case in ("stored", "asked again") else [])


@pytest.mark.parametrize("language", ["es", "en"])
@patch("core.conversation.web_search")
@patch("core.conversation.providers.chat")
def test_guard_an_offer_dropped_with_its_untraced_link_opens_nothing(mock_chat, mock_search, tmp_path, language):
    db, session = fenced(tmp_path, language)
    linked = says(WORDS[language] + " " + INVENTED_LINK + "1")

    reply, _ = run_turn(mock_chat, session, db, PLAN[language], *[linked] * (config.MAX_LINK_CORRECTIONS + 1))

    assert reply == msg("no_confirmed_sources", language)
    assert mock_chat.call_count == config.MAX_LINK_CORRECTIONS + 1
    _, tools = run_turn(mock_chat, session, db, PLAN[language], calls(call(OFFER[language])), says(FINISHED[language]))
    assert (tools, rows_of(db)) == ([NOT_OFFERED], [])
