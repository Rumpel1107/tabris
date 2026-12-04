import config
import contextlib
import importlib
import json
import logging
import pytest
import re
from datetime import date, datetime, timedelta, timezone
from hypothesis import given, strategies as st
from unittest.mock import patch
from zoneinfo import ZoneInfo

from core import providers
from core.conversation import handle_turn
from core.db import create_user, get_messages_since, init_db, save_message, _connect
from core.prompt import HISTORY_CUT_MARK, fence_tool_output
from core.session import Session
from types import SimpleNamespace

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
STAMP = "%Y-%m-%d %H:%M:%S"
LIMA = "America/Lima"


def _recall():
    return importlib.import_module("core.recall")


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = str(tmp_path / "recall_dates.db")
    init_db(path)
    for name, value in (("RECALL_MAX_RESULTS", 5), ("RECALL_MAX_CHARS", 20000), ("MESSAGE_RETENTION_DAYS", 30)):
        monkeypatch.setattr("config." + name, value)
    return path


def _store(db, user_id, role, text, created_at):
    message_id = save_message(db, user_id, role, text)
    with contextlib.closing(_connect(db)) as conn:
        conn.execute("UPDATE messages SET created_at=? WHERE id=?", (created_at, message_id))
        conn.commit()
    return message_id


def _ids(result):
    return [int(i) for i in re.findall(r"\] #(\d+) ", result)]


@pytest.mark.parametrize("texts", [("Antes", "Medianoche", "Noche", "Mañana"), ("Before", "Midnight", "Night", "Tomorrow")])
def test_one_local_day_finds_its_messages_by_the_users_timezone(db, texts):
    user = create_user(db, "Ana", "es", timezone=LIMA)
    times = ("2026-12-01 04:59:59", "2026-12-01 05:00:00", "2026-12-02 03:00:00", "2026-12-02 05:00:00")
    ids = [_store(db, user, "user", text, at) for text, at in zip(texts, times)]

    result = _recall().search_conversation(db, user, LIMA, "", "2026-12-01", "2026-12-01", now=NOW)

    assert result == f"[2026-12-01 22:00] #{ids[2]} user: {texts[2]}{_recall().SEPARATOR}[2026-12-01 00:00] #{ids[1]} user: {texts[1]}"


@pytest.mark.parametrize("label", ["Nota del día", "Note of day"])
def test_a_range_keeps_only_its_local_days_both_ends_included(db, label):
    user = create_user(db, "Ana", "es", timezone=LIMA)
    ids = {day: _store(db, user, "user", f"{label} {day}", f"2026-11-{day} 17:00:00") for day in range(23, 30)}

    result = _recall().search_conversation(db, user, LIMA, "", "2026-11-24", "2026-11-28", now=NOW)

    assert _ids(result) == [ids[d] for d in (28, 27, 26, 25, 24)]


@pytest.mark.parametrize("texts", [
    ("Nota vieja", "Nota del 5 de noviembre", "Nota del 20 de noviembre", "Nota de hoy"),
    ("Old note", "Note of November 5", "Note of November 20", "Today's note"),
])
@pytest.mark.parametrize("from_date, to_date, expected", [
    ("2026-11-20", "", ("12-02", "11-20")),
    ("", "2026-11-20", ("11-20", "11-05")),
    ("2026-10-01", "2026-11-20", ("11-20", "11-05")),
    ("2026-11-20", "2026-12-31", ("12-02", "11-20")),
])
def test_a_lone_date_opens_the_range_to_today_or_from_the_retention_cutoff(db, texts, from_date, to_date, expected):
    user = create_user(db, "Ana", "es", timezone=LIMA)
    times = {"old": "2026-11-02 11:00:00", "11-05": "2026-11-05 17:00:00", "11-20": "2026-11-20 17:00:00", "12-02": "2026-12-02 11:00:00"}
    ids = {key: _store(db, user, "user", text, at) for (key, at), text in zip(times.items(), texts)}

    result = _recall().search_conversation(db, user, LIMA, "", from_date, to_date, now=NOW)

    assert _ids(result) == [ids[key] for key in expected]
    assert texts[0] not in result


@pytest.mark.parametrize("word, flour, sugar", [("harina", "Compré harina", "Compré azúcar"), ("flour", "I bought flour", "I bought sugar")])
def test_words_and_dates_narrow_each_other(db, word, flour, sugar):
    user = create_user(db, "Ana", "es", timezone=LIMA)
    early = _store(db, user, "user", flour, "2026-11-25 17:00:00")
    late = _store(db, user, "user", flour, "2026-11-28 17:00:00")
    other = _store(db, user, "user", sugar, "2026-11-25 18:00:00")
    search = _recall().search_conversation

    assert _ids(search(db, user, LIMA, word, "2026-11-25", "2026-11-25", now=NOW)) == [early]
    assert _ids(search(db, user, LIMA, word, now=NOW)) == [late, early]
    assert _ids(search(db, user, LIMA, "", "2026-11-25", "2026-11-25", now=NOW)) == [other, early]


MALFORMED = ("recall: refused, a date was malformed", "BAD_DATE")
REVERSED = ("recall: refused, the start date is after the end date", "REVERSED_RANGE")
OUTSIDE = ("recall: refused, the dates are outside the kept days", "OUTSIDE_WINDOW")


@pytest.mark.parametrize("word, stored", [("harina", "Compré harina"), ("flour", "I bought flour")])
@pytest.mark.parametrize("from_date, to_date, refusal, name", [
    ("ayer", "", MALFORMED, "from_date"), ("", "yesterday", MALFORMED, "to_date"), ("12/01/2026", "", MALFORMED, "from_date"),
    ("2026-12-1", "", MALFORMED, "from_date"), ("20261201", "", MALFORMED, "from_date"), ("2026-02-30", "", MALFORMED, "from_date"),
    (" 2026-12-01", "", MALFORMED, "from_date"), ("2026-11-28", "2026-11-24", REVERSED, None), ("2026-10-15", "2026-10-01", REVERSED, None),
    ("2026-12-03", "", OUTSIDE, None), ("", "2026-11-01", OUTSIDE, None), ("2026-10-01", "2026-10-15", OUTSIDE, None), ("2026-12-10", "2026-12-20", OUTSIDE, None),
])
def test_a_malformed_date_or_a_reversed_range_is_refused_unread_and_unrepeated(db, caplog, word, stored, from_date, to_date, refusal, name):
    recall = _recall()
    user = create_user(db, "Ana", "es", timezone=LIMA)
    _store(db, user, "user", stored, "2026-12-01 17:00:00")
    expected = getattr(recall, refusal[1]).format(name=name, days=30)

    with caplog.at_level(logging.INFO), patch("core.recall.get_messages_since", wraps=get_messages_since) as read:
        result = recall.search_conversation(db, user, LIMA, word, from_date, to_date, now=NOW)

    lines = [r.getMessage() for r in caplog.records if r.name == "core.recall"]
    assert (result, read.call_count, lines) == (expected, 0, [refusal[0]])
    assert not [d for d in (from_date, to_date) if d and any(d in text for text in [result, *lines])]


@pytest.mark.parametrize("query", ["", "¿?"])
def test_a_date_alone_is_a_search_and_textless_messages_never_come_back(db, query):
    recall = _recall()
    user = create_user(db, "Ana", "es", timezone=LIMA)
    spanish = _store(db, user, "user", "Hablamos del viaje", "2026-12-01 17:00:00")
    english = _store(db, user, "user", "We talked about the trip", "2026-12-01 18:00:00")
    textless = [_store(db, user, "user", text, at) for text, at in (("", "2026-12-01 19:00:00"), ("   ", "2026-12-01 20:00:00"))]

    result = recall.search_conversation(db, user, LIMA, query, "2026-12-01", "2026-12-01", now=NOW)

    assert _ids(result) == [english, spanish]
    assert not [i for i in textless if f"#{i} " in result]
    assert recall.search_conversation(db, user, LIMA, query, now=NOW) == recall.NO_WORDS


@given(t=st.text(), d=st.dates())
def test_rule_a_date_parses_only_as_its_own_iso_form(t, d):
    parse_day = _recall().parse_day
    assert parse_day(t) is None or parse_day(t).isoformat() == t
    assert parse_day(d.isoformat()) == d


@given(d=st.dates(date(2000, 1, 1), date(2037, 12, 31)), zone=st.sampled_from(["UTC", LIMA, "America/Santiago", "Europe/Helsinki", "Pacific/Kiritimati", "Pacific/Pago_Pago"]))
def test_rule_a_local_day_bounds_hold_exactly_that_day(d, zone):
    start, end = (datetime.strptime(s, STAMP).replace(tzinfo=timezone.utc) for s in _recall().local_day_bounds(d, zone))
    assert start < end
    assert [t.astimezone(ZoneInfo(zone)).date() for t in (start, end - timedelta(seconds=1), end)] == [d, d, d + timedelta(days=1)]


@pytest.mark.parametrize("stored", ["Hablamos del viaje a Cusco", "We talked about the trip to Cusco"])
@pytest.mark.parametrize("dated", [True, False])
@patch("core.conversation.providers.chat")
def test_handle_turn_passes_the_dates_through(mock_chat, db, stored, dated):
    recall = _recall()
    user = create_user(db, "Ana", "es", timezone=LIMA)
    moment = datetime.now(timezone.utc) - timedelta(days=1)
    _store(db, user, "user", stored, moment.strftime(STAMP))
    day = moment.astimezone(ZoneInfo(LIMA)).date().isoformat()
    arguments = {"from_date": day, "to_date": day} if dated else {"query": "harina", "from_date": "ayer"}
    expected = recall.search_conversation(db, user, LIMA, "", day, day) if dated else recall.BAD_DATE.format(name="from_date")
    call = SimpleNamespace(id="c1", function=SimpleNamespace(name="search_conversation", arguments=json.dumps(arguments)))
    mock_chat.side_effect = [providers.ChatResponse(content=None, tool_calls=[call]), providers.ChatResponse(content="Listo", tool_calls=None)]
    session = Session(user_id=user, language="es", conversation_history=[{"role": "system", "content": "sys"}])
    handle_turn(session,"¿de qué hablamos ayer? what did we talk about yesterday?", "general", db)

    tool_messages = [m["content"] for m in mock_chat.call_args_list[1].args[1] if m["role"] == "tool"]
    assert tool_messages == [fence_tool_output(expected)]
    assert (stored in tool_messages[0]) is dated
    parameters = recall.SEARCH_CONVERSATION_TOOL["function"]["parameters"]
    assert (parameters["properties"]["from_date"]["type"], parameters["properties"]["to_date"]["type"], parameters["required"]) == ("string", "string", [])


def test_guard_the_description_quotes_the_history_cut_mark_and_the_window():
    description = _recall().SEARCH_CONVERSATION_TOOL["function"]["description"]
    assert HISTORY_CUT_MARK.strip() in description
    assert f"last {config.MESSAGE_RETENTION_DAYS} days" in description


@pytest.mark.parametrize("word, stored", [("harina", "Compré harina hoy"), ("flour", "I bought flour today")])
@pytest.mark.parametrize("from_date, to_date, found", [
    ("", "9999-12-31", True),
    ("0001-01-01", "", True),
    ("0001-01-01", "9999-12-31", True),
    ("9999-12-31", "", False),
    ("", "0999-01-01", False),
    ("", "0001-01-01", False),
])
def test_a_calendar_edge_date_is_clamped_or_refused_never_raised(db, word, stored, from_date, to_date, found):
    recall = _recall()
    user = create_user(db, "Ana", "es", timezone="Pacific/Kiritimati")
    message_id = _store(db, user, "user", stored, "2026-12-02 10:00:00")

    result = recall.search_conversation(db, user, "Pacific/Kiritimati", word, from_date, to_date, now=NOW)

    assert _ids(result) == [message_id] if found else result == recall.OUTSIDE_WINDOW.format(days=30)


@pytest.mark.parametrize("label", ["Nota", "Note"])
def test_only_the_results_returned_are_rendered(db, label):
    recall = _recall()
    user = create_user(db, "Ana", "es", timezone=LIMA)
    for hour in range(12):
        _store(db, user, "user", f"{label} {hour}", f"2026-12-01 {hour + 6:02d}:00:00")

    with patch("core.recall.stamp_time", wraps=recall.stamp_time) as stamp:
        recall.search_conversation(db, user, LIMA, label, now=NOW)

    assert stamp.call_count == 5


@pytest.mark.parametrize("word, stored", [("harina", "Compré harina"), ("flour", "I bought flour")])
def test_the_window_refusal_names_the_configured_days(db, monkeypatch, word, stored):
    monkeypatch.setattr("config.MESSAGE_RETENTION_DAYS", 7)
    recall = _recall()
    user = create_user(db, "Ana", "es", timezone=LIMA)
    _store(db, user, "user", stored, "2026-11-20 17:00:00")

    result = recall.search_conversation(db, user, LIMA, word, "", "2026-11-20", now=NOW)

    assert result == recall.OUTSIDE_WINDOW.format(days=7)
    assert "30" not in result
