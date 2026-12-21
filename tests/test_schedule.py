import contextlib
import logging
import os
import re
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from datetime import date, datetime, time, timedelta, timezone
from hypothesis import assume, example, given, strategies as st
from zoneinfo import ZoneInfo

import core.db as store
import core.schedule as schedule
from core.conversation import undo_last_turn
from core.db import add_scheduled_task, create_user_with_channel, delete_user_completely, get_messages, init_db, save_message, _connect
from core.schedule import parse_when
from core.session import Session
from core.strings import msg

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
WHEN_PATTERN = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
ZONES = ["UTC", "America/Lima", "Europe/Berlin", "Asia/Kolkata", "Australia/Lord_Howe"]
PILL = {"es": "tomar la pastilla", "en": "take the pill"}
ALL = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEK = ALL[:5]
INTERVAL = {"days": ALL, "every_minutes": 45, "window_end": "20:00"}
MINUTES = st.datetimes(min_value=datetime(2001, 1, 1), max_value=datetime(2099, 12, 31)).map(lambda d: d.replace(second=0, microsecond=0))
NOT_SCHEDULED = "Nothing was scheduled: "


def setup_user(tmp_path, language="en", zone="America/Lima", name="Lena", key="key-1"):
    db = str(tmp_path / "test.db")
    init_db(db)
    user_id = create_user_with_channel(db, name, "discord", key, language=language, timezone=zone)
    return db, Session(user_id=user_id, language=language, channel="discord", key=key)


def rows_of(db, user_id=None):
    with contextlib.closing(_connect(db)) as conn:
        found = conn.execute("SELECT * FROM scheduled_tasks WHERE user_id IS ? OR ? IS NULL ORDER BY id", (user_id, user_id)).fetchall()
    return [dict(row) for row in found]


def fill(db, user_id, count, prefix="tarea"):
    for number in range(count):
        add_scheduled_task(db, user_id, f"{prefix} {number}", "discord", "key-1", "2030-01-01", "09:00", f"2030-01-01 14:{number:02d}:00", max_active=50)


@pytest.mark.parametrize("when, zone, expected", [
    ("2026-12-16 09:00", "America/Lima", datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)),
    ("  2026-12-16 09:00 ", "America/Lima", datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)),
    ("2026-03-29 02:30", "Europe/Berlin", datetime(2026, 3, 29, 1, 30, tzinfo=timezone.utc)),
    ("mañana", "UTC", "unreadable"), ("tomorrow", "UTC", "unreadable"), ("16/12 9am", "UTC", "unreadable"),
    ("2026-12-16 9:00", "UTC", "unreadable"), ("2026-12-16T09:00", "UTC", "unreadable"),
    ("2026-12-16 09:00-05:00", "UTC", "unreadable"), ("2026-02-30 09:00", "UTC", "unreadable"),
    ("2026-12-15 10:00", "America/Lima", "past"), ("2026-12-15 09:59", "America/Lima", "past"),
])
def test_parse_when_reads_a_local_time_and_refuses_what_it_cannot_read_or_is_not_future(when, zone, expected):
    now = NOW if zone != "Europe/Berlin" else datetime(2026, 3, 28, 12, 0, tzinfo=timezone.utc)
    if isinstance(expected, str):
        with pytest.raises(ValueError, match=f"^{expected}$"):
            parse_when(when, zone, now)
        return
    result = parse_when(when, zone, now)
    assert result == expected and result.utcoffset() == timedelta(0)


@given(MINUTES, st.sampled_from(ZONES), st.datetimes(min_value=datetime(2001, 1, 1), max_value=datetime(2099, 12, 31), timezones=st.just(timezone.utc)))
def test_parse_when_rule_past_iff_not_after_now_and_wall_time_kept(local, zone_name, now):
    zone = ZoneInfo(zone_name)
    instant = local.replace(tzinfo=zone, fold=0).astimezone(timezone.utc)
    if instant <= now:
        with pytest.raises(ValueError, match="^past$"):
            parse_when(local.strftime("%Y-%m-%d %H:%M"), zone_name, now)
        return
    result = parse_when(local.strftime("%Y-%m-%d %H:%M"), zone_name, now)
    assert result > now and result.utcoffset() == timedelta(0)
    read = result.astimezone(zone).replace(tzinfo=None)
    if instant.astimezone(zone).replace(tzinfo=None) == local:
        assert read == local
    else:
        assert timedelta(0) < read - local <= timedelta(hours=1)


@given(st.text().filter(lambda text: not re.fullmatch(WHEN_PATTERN, text.strip())))
def test_parse_when_rule_unreadable_text(text):
    with pytest.raises(ValueError, match="^unreadable$"):
        parse_when(text, "UTC", NOW)


STORED_ES = "⏰ Te recordaré «llamar al banco» el miércoles 16 de diciembre a las 09:00. Tienes 1 de 50 tareas activas."
STORED_EN = "⏰ I'll remind you of \"call the bank\" on Wednesday, December 16 at 09:00. You have 1 of 50 active tasks."
BERLIN = (datetime(2026, 3, 28, 12, 0, tzinfo=timezone.utc), "Europe/Berlin", "2026-03-29 02:30", "2026-03-29", "03:30", "2026-03-29 01:30:00")
LIMA = (NOW, "America/Lima", "2026-12-16 09:00", "2026-12-16", "09:00", "2026-12-16 14:00:00")


FAR = (NOW, "America/Lima", "2029-03-01 09:00", "2029-03-01", "09:00", "2029-03-01 14:00:00")


@pytest.mark.parametrize("language, text, confirmation, case, own, other", [
    ("es", "llamar al banco", STORED_ES, LIMA, 0, 0),
    ("en", "call the bank", STORED_EN, LIMA, 0, 0),
    ("es", "llamar al banco", STORED_ES.replace("miércoles 16 de diciembre a las 09:00", "domingo 29 de marzo a las 03:30"), BERLIN, 0, 0),
    ("en", "call the bank", STORED_EN.replace("Wednesday, December 16 at 09:00", "Sunday, March 29 at 03:30"), BERLIN, 0, 0),
    ("es", "llamar al banco", STORED_ES.replace("miércoles 16 de diciembre", "jueves 1 de marzo"), FAR, 0, 0),
    ("en", "b" * 500, STORED_EN.replace("call the bank", "b" * 500), LIMA, 0, 0),
    ("es", "llamar al banco", STORED_ES.replace("1 de 50", "50 de 50"), LIMA, 49, 0),
    ("en", "call the bank", STORED_EN, LIMA, 0, 50),
])
def test_a_one_off_task_is_stored_and_confirmed_by_code(tmp_path, caplog, language, text, confirmation, case, own, other):
    now, zone, when, local_date, local_time, due_at = case
    db, session = setup_user(tmp_path, language, zone)
    fill(db, session.user_id, own)
    fill(db, create_user_with_channel(db, "Marco", "discord", "key-2"), other)
    confirmations = {}

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        result = schedule.schedule_reminder(db, session, zone, confirmations, text, when, now=now)

    *earlier, row = rows_of(db, session.user_id)
    assert len(earlier) == own
    assert result == f"Scheduled task [{row['id']}] for {local_date} {local_time} local time. The code adds the confirmation to your reply."
    assert [m for m in caplog.messages if m.endswith(f"stored, {own + 1} active")] and not any(text in m for m in caplog.messages)
    assert (row["kind"], row["channel"], row["key"], row["state"]) == ("reminder", "discord", "key-1", "active")
    assert (row["local_date"], row["local_time"], row["due_at"]) == (local_date, local_time, due_at)
    assert (row["attempts"], row["occurrences"]) == (0, 0)
    assert all(row[column] is None for column in ("days", "until_date", "times", "done_at", "claimed_at"))
    assert confirmations == {row["id"]: confirmation}


REPEATS = [
    ({"days": ALL, "until": "2027-01-31", "times": 3}, "until_and_times", "give `until` or `times`, not both."),
    ({"days": ALL, "times": 0}, "times_below_one", "`times` must be 1 or more."),
    *[(rule, "times_below_one", "`times` must be 1 or more.") for rule in (
        {"days": ["wed"], "every_minutes": 5, "times": 6.0}, {"days": ["wed"], "every_minutes": 5, "times": "6"},
        {**INTERVAL, "times": True}, {**INTERVAL, "times": 2.5}, {"days": ALL, "times": 3.0},
        {"days": ALL, "times": float("nan")}, {"days": ALL, "times": [3]}, {"days": ALL, "times": False},
    )],
    ({"days": ["thu"], "until": "2026-12-16"}, "until_before_first", "`until` 2026-12-16 is before the first time it would be sent, 2026-12-17. Ask the user for a later end date."),
    *[(rule, "end_without_days", "`until` and `times` need `days`; a reminder sent once has no end.") for rule in ({"until": "2027-01-31"}, {"times": 3})],
    *[({"days": days}, "unknown_day", "`days` may hold only mon, tue, wed, thu, fri, sat, sun.") for days in (["Mon"], ["lunes"], [["mon"]])],
    *[({"days": ALL, "until": until}, "until_unreadable", "`until` must be a local date written YYYY-MM-DD.") for until in ("31/01/2027", "20270131", "2027-02-30")],
    ({"days": ALL, "times": 10**9}, "too_far", "the last time it would be sent falls after 9999-12-31."),
    ({"days": []}, "days_empty", "`days` is empty: leave it out for a reminder sent once."),
    *[({**INTERVAL, "every_minutes": every}, "interval_too_short", "`every_minutes` must be a whole number of minutes, 1 or more.") for every in (0, -5, 1.5, "45")],
    *[(rule, "interval_incomplete", "`window_end` goes only with `every_minutes`, and `every_minutes` needs `window_end` or `times`.")
      for rule in ({"days": ALL, "every_minutes": 45}, {"days": ALL, "window_end": "20:00"}, {"days": ALL, "window_end": "20:00", "times": 3})],
    ({"every_minutes": 45, "window_end": "20:00"}, "interval_without_days", "`every_minutes` needs `days`; all seven for every day."),
    ({"every_minutes": 5, "times": 6}, "interval_without_days", "`every_minutes` needs `days`; all seven for every day."),
    *[({"days": days, "every_minutes": 1, **end}, "too_many_a_day", f"`every_minutes` 1 from 08:00 to {to} sends {sends} times a day; a series sends at most 60 times a day. "
       "Ask the user for a longer interval, a shorter window or fewer times.") for days, end, to, sends in ((ALL, {"window_end": "19:00"}, "19:00", 661), (["wed"], {"times": 61}, "09:00", 61))],
    ({"days": ["wed"], "every_minutes": 5, "times": 1}, "window_too_short", "`every_minutes` with `times` 1 is a single send: schedule a plain reminder, with no `every_minutes` and no `days`."),
    ({"days": ["wed"], "every_minutes": 30, "times": 40}, "run_past_midnight", "`every_minutes` 30, `times` 40 from 08:00 would end past 23:59 on the clock; "
     "a window ends on the day it starts. Ask the user for fewer times or a shorter interval."),
    *[({**INTERVAL, "window_end": end}, "window_end_unreadable", "`window_end` must be a local time written HH:MM.") for end in ("20", "8:00", "25:00")],
    ({**INTERVAL, "window_end": "08:00"}, "window_end_not_after_start", "`window_end` 08:00 is not after the window's start, 08:00; a window ends on the day it starts."),
    ({**INTERVAL, "window_end": "08:30"}, "window_too_short", "every 45 minutes from 08:00 to 08:30 fits only one time. Ask the user for a longer window or a shorter interval."),
    ({**INTERVAL, "every_minutes": 10**12}, "window_too_short", "every 1000000000000 minutes from 08:00 to 20:00 fits only one time. Ask the user for a longer window or a shorter interval."),
    ({"for_days": 5}, "for_days_without_days", "`for_days` needs `days`; a reminder sent once has no end."),
    *[({"days": ALL, "for_days": 5, **end}, "for_days_and_end", "give `for_days`, `until` or `times`, only one.") for end in ({"until": "2027-01-31"}, {"times": 3})],
    ({"days": ALL, "for_days": 0}, "for_days_below_one", "`for_days` must be 1 or more."),
    *[({"days": ALL, "for_days": value}, "for_days_below_one", "`for_days` must be 1 or more.") for value in ("14", True)],
    ({**INTERVAL, "times": 10**12}, "too_far", "the last time it would be sent falls after 9999-12-31."),
    ({"days": ALL, "for_days": 10**9}, "too_far", "the last time it would be sent falls after 9999-12-31."),
]


@pytest.mark.parametrize("language, text, when, refusal, kind, recurrence", [
    *[(*(("es", "llamar al banco") if n % 2 else ("en", "call the bank")), "2026-12-16 08:00", reason, kind, rule) for n, (rule, kind, reason) in enumerate(REPEATS)],
    ("en", "call the bank", "2026-12-14 09:00", "2026-12-14 09:00 is on a date before the user's current local date. Ask the user for today or a later day.", "past", INTERVAL),
    ("en", "call the bank", "9999-12-31 08:00", "the last time it would be sent falls after 9999-12-31.", "too_far", {"days": ["mon"]}),
    ("es", "llamar al banco", "mañana", "`when` must be the user's local time written YYYY-MM-DD HH:MM. Ask the user for the date and time.", "unreadable", {}),
    ("en", "call the bank", "tomorrow", "`when` must be the user's local time written YYYY-MM-DD HH:MM. Ask the user for the date and time.", "unreadable", {}),
    ("es", "llamar al banco", "2026-12-15 09:00", "2026-12-15 09:00 is not after the user's current local time. Ask the user for a time in the future.", "past", {}),
    ("en", "   ", "2026-12-16 09:00", "the text is empty.", "empty", {}),
    ("es", "\N{ZERO WIDTH SPACE}", "2026-12-16 09:00", "the text is empty.", "empty", {}),
    ("en", "a" * 501, "2026-12-16 09:00", "the text is longer than 500 characters.", "too_long", {}),
    ("es", "llamar al banco", "2026-12-16 09:00", "the user already has 50 active tasks.", "limit", {}),
])
def test_what_is_refused_stores_nothing_and_confirms_nothing(tmp_path, caplog, language, text, when, refusal, kind, recurrence):
    db, session = setup_user(tmp_path, language)
    fill(db, session.user_id, 50 if kind == "limit" else 0)
    confirmations = {}

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        result = schedule.schedule_reminder(db, session, "America/Lima", confirmations, text, when, now=NOW, **recurrence)

    assert result == NOT_SCHEDULED + refusal
    assert len(rows_of(db, session.user_id)) == (50 if kind == "limit" else 0)
    assert confirmations == {}
    assert [m for m in caplog.messages if m.endswith(f"refused, {kind}")]
    if kind != "empty":
        assert not any(text in m for m in caplog.messages)


@pytest.mark.parametrize("language, text, count, prefill", [
    ("es", "llamar al banco", "1 de 50", 0), ("en", "call the bank", "1 of 50", 0),
    ("es", "llamar al banco", "50 de 50", 49), ("en", "call the bank", "50 of 50", 49),
])
def test_the_same_task_asked_again_is_not_stored_twice(tmp_path, caplog, language, text, count, prefill):
    db, session = setup_user(tmp_path, language)
    other_id = create_user_with_channel(db, "Marco", "discord", "key-2")
    fill(db, session.user_id, prefill)
    confirmations = {}
    schedule.schedule_reminder(db, session, "America/Lima", confirmations, text, "2026-12-16 09:00", now=NOW)
    first_id = rows_of(db, session.user_id)[-1]["id"]

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        again = schedule.schedule_reminder(db, session, "America/Lima", confirmations, text, "2026-12-16 09:00", now=NOW)

    assert len(rows_of(db)) == prefill + 1
    assert again == f"Already scheduled as task [{first_id}] for 2026-12-16 09:00 local time; nothing new was stored. The code adds the confirmation to your reply."
    assert [m for m in caplog.messages if m.endswith("asked again, nothing stored")] and not any(text in m for m in caplog.messages)
    assert list(confirmations) == [first_id] and count in confirmations[first_id]
    if not prefill:
        schedule.schedule_reminder(db, session, "America/Lima", confirmations, text, "2026-12-16 10:00", now=NOW)
        schedule.schedule_reminder(db, session, "America/Lima", confirmations, text + " hoy", "2026-12-16 09:00", now=NOW)
        schedule.schedule_reminder(db, Session(user_id=other_id, language=language, channel="discord", key="key-2"), "America/Lima", {}, text, "2026-12-16 09:00", now=NOW)
        assert len(rows_of(db, session.user_id)) == 3 and len(rows_of(db, other_id)) == 1


DAYS = st.sets(st.sampled_from(ALL), min_size=1).map(lambda chosen: ",".join(day for day in ALL if day in chosen))
CLOCK = st.builds(lambda hour, minute: f"{hour:02d}:{minute:02d}", st.integers(0, 23), st.integers(0, 59))
EVERY = ",".join(ALL)


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), CLOCK, DAYS, st.sampled_from(ZONES))
@example(date(2027, 3, 26), "08:00", EVERY, "Europe/Berlin")
@example(date(2027, 3, 26), "02:30", EVERY, "Europe/Berlin")
def test_next_occurrence_rule_on_a_chosen_day_later_and_at_its_local_time(start, clock, days, zone_name):
    zone, chosen = ZoneInfo(zone_name), {ALL.index(name) for name in days.split(",")}
    day, instant = start, schedule.occurrence_due(start, clock, zone_name)
    for _ in range(20):
        following, later = schedule.next_occurrence(day, clock, days, zone_name)
        local = datetime.combine(following, time.fromisoformat(clock))
        exists = local.replace(tzinfo=zone).astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == local
        assert following.weekday() in chosen and later > instant
        assert not any((day + timedelta(days=step)).weekday() in chosen for step in range(1, (following - day).days))
        assert not exists or later.astimezone(zone).strftime("%H:%M") == clock
        day, instant = following, later


@pytest.mark.parametrize("zone, clock, days, day, expected_day, expected_utc", [
    ("Europe/Berlin", "08:00", EVERY, date(2027, 3, 27), date(2027, 3, 28), datetime(2027, 3, 28, 6, 0, tzinfo=timezone.utc)),
    ("Europe/Berlin", "08:00", EVERY, date(2027, 10, 30), date(2027, 10, 31), datetime(2027, 10, 31, 7, 0, tzinfo=timezone.utc)),
    ("Europe/Berlin", "02:30", EVERY, date(2027, 3, 27), date(2027, 3, 28), datetime(2027, 3, 28, 1, 30, tzinfo=timezone.utc)),
    ("Europe/Berlin", "02:30", EVERY, date(2027, 10, 30), date(2027, 10, 31), datetime(2027, 10, 31, 0, 30, tzinfo=timezone.utc)),
    ("Pacific/Apia", "08:00", EVERY, date(2011, 12, 29), date(2011, 12, 31), datetime(2011, 12, 30, 18, 0, tzinfo=timezone.utc)),
    ("America/Lima", "08:00", "mon,thu", date(2026, 12, 17), date(2026, 12, 21), datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)),
])
def test_next_occurrence_examples_across_daylight_saving_and_weekdays(zone, clock, days, day, expected_day, expected_utc):
    assert schedule.next_occurrence(day, clock, days, zone) == (expected_day, expected_utc)


SERIES_ES = "⏰ Te recordaré «tomar la pastilla» {} Tienes 1 de 50 tareas activas."
SERIES_EN = "⏰ I'll remind you of \"take the pill\" {} You have 1 of 50 active tasks."
ONCE_ES, ONCE_EN = "el miércoles 16 de diciembre a las 08:00.", "on Wednesday, December 16 at 08:00."
BERLIN_NOW = datetime(2027, 3, 26, 12, 0, tzinfo=timezone.utc)
SERIES = [
    ("America/Lima", "2026-12-16 08:00", {"days": ALL, "times": 10}, EVERY, "2026-12-16", "08:00", "2026-12-16 13:00:00",
     "todos los días a las 08:00, del miércoles 16 al viernes 25 de diciembre.", "every day at 08:00, from Wednesday, December 16 to Friday, December 25.", {}),
    ("America/Lima", "2026-12-16 08:00", {"days": ["thu", "mon"], "until": "2027-01-31"}, "mon,thu", "2026-12-17", "08:00", "2026-12-17 13:00:00",
     "los lunes y jueves a las 08:00, del jueves 17 de diciembre al jueves 28 de enero.", "on Mondays and Thursdays at 08:00, from Thursday, December 17 to Thursday, January 28.", {}),
    ("America/Lima", "2026-12-16 08:00", {"days": ["thu", "mon", "mon"], "times": 3}, "mon,thu", "2026-12-17", "08:00", "2026-12-17 13:00:00",
     "los lunes y jueves a las 08:00, del jueves 17 al jueves 24 de diciembre.", "on Mondays and Thursdays at 08:00, from Thursday, December 17 to Thursday, December 24.", {}),
    ("America/Lima", "2026-12-16 08:00", {"days": ["fri", "mon", "wed"]}, "mon,wed,fri", "2026-12-16", "08:00", "2026-12-16 13:00:00",
     "los lunes, miércoles y viernes a las 08:00, desde el miércoles 16 de diciembre.", "on Mondays, Wednesdays and Fridays at 08:00, starting Wednesday, December 16.", {}),
    ("America/Lima", "2026-12-16 08:00", {"days": ALL, "times": 1}, EVERY, "2026-12-16", "08:00", "2026-12-16 13:00:00", ONCE_ES, ONCE_EN, {}),
    ("America/Lima", "2026-12-16 08:00", {"days": ALL, "until": "2026-12-16"}, EVERY, "2026-12-16", "08:00", "2026-12-16 13:00:00", ONCE_ES, ONCE_EN, {}),
    ("Europe/Berlin", "2027-03-28 02:30", {"days": ALL}, EVERY, "2027-03-28", "02:30", "2027-03-28 01:30:00",
     "todos los días a las 02:30, desde el domingo 28 de marzo.", "every day at 02:30, starting Sunday, March 28.", {}),
    *[("America/Lima", when, rule, days, *first, f"{es}.", f"{en}.", extra) for when, rule, days, first, es, en, extra in [
        ("2026-12-16 09:00", {"days": WEEK, "every_minutes": 45, "window_end": "20:00", "for_days": 14}, "mon,tue,wed,thu,fri", ("2026-12-16", "09:00", "2026-12-16 14:00:00"),
         "de lunes a viernes, cada 45 minutos de 09:00 a 19:30, del miércoles 16 al martes 29 de diciembre", "Monday to Friday, every 45 minutes from 09:00 to 19:30, from Wednesday, December 16 to Tuesday, December 29", {"until": "2026-12-29", "window": (45, "09:00", "19:30")}),
        ("2026-12-16 09:00", {"days": ALL, "every_minutes": 45, "window_end": "20:00"}, EVERY, ("2026-12-16", "09:00", "2026-12-16 14:00:00"),
         "todos los días, cada 45 minutos de 09:00 a 19:30, desde el miércoles 16 de diciembre", "every day, every 45 minutes from 09:00 to 19:30, starting Wednesday, December 16", {"window": (45, "09:00", "19:30")}),
        ("2026-12-16 09:00", {"days": ["wed"], "every_minutes": 15, "window_end": "09:15", "for_days": 1}, "wed", ("2026-12-16", "09:00", "2026-12-16 14:00:00"),
         "el miércoles 16 de diciembre, cada 15 minutos de 09:00 a 09:15", "on Wednesday, December 16, every 15 minutes from 09:00 to 09:15", {"until": "2026-12-16", "window": (15, "09:00", "09:15")}),
        ("2026-12-16 09:00", {"days": ["sat"], "every_minutes": 60, "window_end": "12:00", "until": "2026-12-26"}, "sat", ("2026-12-19", "09:00", "2026-12-19 14:00:00"),
         "los sábados, cada hora de 09:00 a 12:00, del sábado 19 al sábado 26 de diciembre", "on Saturdays, every hour from 09:00 to 12:00, from Saturday, December 19 to Saturday, December 26", {"window": (60, "09:00", "12:00")}),
        ("2026-12-16 09:00", {"days": ["mon", "tue", "wed"], "every_minutes": 120, "window_end": "13:00", "until": "2026-12-23"}, "mon,tue,wed", ("2026-12-16", "09:00", "2026-12-16 14:00:00"),
         "de lunes a miércoles, cada 2 horas de 09:00 a 13:00, del miércoles 16 al miércoles 23 de diciembre", "Monday to Wednesday, every 2 hours from 09:00 to 13:00, from Wednesday, December 16 to Wednesday, December 23", {"window": (120, "09:00", "13:00")}),
        ("2026-12-16 09:00", {"days": ["sat"], "every_minutes": 90, "window_end": "12:00", "until": "2026-12-26"}, "sat", ("2026-12-19", "09:00", "2026-12-19 14:00:00"),
         "los sábados, cada 90 minutos de 09:00 a 12:00, del sábado 19 al sábado 26 de diciembre", "on Saturdays, every 90 minutes from 09:00 to 12:00, from Saturday, December 19 to Saturday, December 26", {"window": (90, "09:00", "12:00")}),
        ("2026-12-16 08:00", {"days": ALL, "for_days": 10}, EVERY, ("2026-12-16", "08:00", "2026-12-16 13:00:00"),
         "todos los días a las 08:00, del miércoles 16 al viernes 25 de diciembre", "every day at 08:00, from Wednesday, December 16 to Friday, December 25", {"until": "2026-12-25"}),
        ("2026-12-16 08:00", {"days": WEEK}, "mon,tue,wed,thu,fri", ("2026-12-16", "08:00", "2026-12-16 13:00:00"),
         "de lunes a viernes a las 08:00, desde el miércoles 16 de diciembre", "Monday to Friday at 08:00, starting Wednesday, December 16", {}),
        ("2026-12-16 08:00", {"days": ["sat", "sun", "mon"]}, "mon,sat,sun", ("2026-12-19", "08:00", "2026-12-19 13:00:00"),
         "los lunes, sábados y domingos a las 08:00, desde el sábado 19 de diciembre", "on Mondays, Saturdays and Sundays at 08:00, starting Saturday, December 19", {}),
    ]],
]


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("zone, when, rule, days, local_date, local_time, due_at, span_es, span_en, extra", SERIES)
def test_a_recurring_task_is_stored_and_confirmed_by_code(tmp_path, caplog, language, zone, when, rule, days, local_date, local_time, due_at, span_es, span_en, extra):
    db, session = setup_user(tmp_path, language, zone)
    confirmations = {}

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        result = schedule.schedule_reminder(db, session, zone, confirmations, PILL[language], when, now=BERLIN_NOW if zone == "Europe/Berlin" else NOW, **rule)

    (row,) = rows_of(db, session.user_id)
    assert result.startswith(f"Scheduled task [{row['id']}] ")
    assert (row["days"], row["until_date"], row["times"], row["occurrences"]) == (days, extra.get("until", rule.get("until")), rule.get("times"), 0)
    assert (row["every_minutes"], row["window_start"], row["window_end"]) == extra.get("window", (None, None, None))
    assert (row["local_date"], row["local_time"], row["due_at"]) == (local_date, local_time, due_at)
    assert confirmations == {row["id"]: (SERIES_ES.format(span_es) if language == "es" else SERIES_EN.format(span_en))}
    assert [m for m in caplog.messages if m.endswith("1 active")] and not any(PILL[language] in m for m in caplog.messages)


def test_an_older_database_gains_the_table_on_start_and_starting_twice_changes_nothing(tmp_path):
    db = str(tmp_path / "old.db")
    init_db(db)
    with contextlib.closing(_connect(db)) as conn:
        conn.execute("DROP TABLE scheduled_tasks")
        conn.commit()

    init_db(db)
    init_db(db)

    with contextlib.closing(_connect(db)) as conn:
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(scheduled_tasks)")]
        keys = conn.execute("PRAGMA foreign_key_list(scheduled_tasks)").fetchall()
    assert columns == ["id", "user_id", "kind", "text", "channel", "key", "local_date", "local_time", "due_at", "days", "until_date", "times", "occurrences", "state", "done_at", "attempts", "claimed_at", "created_at", "every_minutes", "window_start", "window_end"]
    assert [(key["table"], key["on_delete"]) for key in keys] == [("users", "CASCADE")]
    fill(db, create_user_with_channel(db, "Lena", "discord", "key-1"), 1)
    with contextlib.closing(_connect(db)) as conn:
        for column in columns[-3:]:
            conn.execute(f"ALTER TABLE scheduled_tasks DROP COLUMN {column}")
        conn.commit()

    init_db(db)
    init_db(db)

    with contextlib.closing(_connect(db)) as conn:
        (row,) = conn.execute("SELECT * FROM scheduled_tasks").fetchall()
    assert sorted(row.keys()) == sorted(columns) and (row["text"], row["every_minutes"], row["window_start"], row["window_end"]) == ("tarea 0", None, None, None)


TEXTS = {"es": "llamar al banco", "en": "call the bank"}
OTHER_TEXTS = {"es": "pagar la luz", "en": "pay the power bill"}
WEEKDAY = {"es": "miércoles", "en": "Wednesday"}
LANGUAGES = pytest.mark.parametrize("language", ["es", "en"])


def at(hour, minute, second=0):
    return datetime(2026, 12, 16, hour, minute, second, tzinfo=timezone.utc)


def add_task(db, user_id, text, due, channel="discord", key="42"):
    return add_scheduled_task(db, user_id, text, channel, key, "2026-12-16", "09:00", due.strftime("%Y-%m-%d %H:%M:%S"), max_active=50)


def row_of(db, task_id):
    return next(row for row in rows_of(db) if row["id"] == task_id)


@LANGUAGES
def test_a_due_task_is_claimed_once_and_again_only_after_its_claim_goes_stale(tmp_path, language):
    db, session = setup_user(tmp_path, language, key="42")
    first, _, _ = add_task(db, session.user_id, TEXTS[language], at(14, 0))
    second, _, _ = add_task(db, session.user_id, TEXTS[language], at(14, 10))
    cli, _, created = add_task(db, session.user_id, OTHER_TEXTS[language], at(14, 0), channel="cli")
    claimed = lambda now: [task["id"] for task in schedule.claim_due(db, "discord", now)]

    assert created is True
    assert claimed(at(14, 0, 30)) == [first]
    assert claimed(at(14, 4, 59)) == []
    assert claimed(at(14, 5, 31)) == [first]
    store.finish_task(db, first, "2026-12-16 14:06:00")
    assert claimed(at(14, 20)) == [second]
    assert row_of(db, cli)["claimed_at"] is None


def test_a_task_claimed_by_another_connection_first_is_not_claimed_again(tmp_path, monkeypatch):
    db, session = setup_user(tmp_path, "en", key="42")
    task_id, _, _ = add_task(db, session.user_id, TEXTS["en"], at(14, 0))
    real, fired = store._connect, []

    class Proxy:
        def __init__(self, conn):
            self._conn = conn

        def __getattr__(self, name):
            return getattr(self._conn, name)

        def execute(self, sql, params=()):
            if not fired and "UPDATE scheduled_tasks SET claimed_at" in " ".join(sql.split()):
                fired.append(sql)
                other = real(db)
                other.execute("UPDATE scheduled_tasks SET claimed_at='2026-12-16 14:00:30' WHERE id=?", (task_id,))
                other.commit()
                other.close()
            return self._conn.execute(sql, params)

    monkeypatch.setattr(store, "_connect", lambda path: Proxy(real(path)))

    assert schedule.claim_due(db, "discord", at(14, 0, 30)) == []
    assert fired and row_of(db, task_id)["claimed_at"] == "2026-12-16 14:00:30"


@LANGUAGES
@pytest.mark.parametrize("change", ["unlinked", "reassigned"])
def test_a_task_whose_destination_is_no_longer_its_users_fails_at_claim_unsent(tmp_path, caplog, language, change):
    db, session = setup_user(tmp_path, language, key="42")
    other = create_user_with_channel(db, "Marco", "discord", "7")
    task_id, _, _ = add_task(db, session.user_id, TEXTS[language], at(14, 0))
    with contextlib.closing(_connect(db)) as conn:
        if change == "unlinked":
            conn.execute("DELETE FROM user_channels WHERE user_id=?", (session.user_id,))
        else:
            conn.execute("UPDATE scheduled_tasks SET user_id=? WHERE id=?", (other, task_id))
        conn.commit()

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        claimed = schedule.claim_due(db, "discord", at(14, 0, 30))

    row = row_of(db, task_id)
    dropped = [m for m in caplog.messages if "destination no longer theirs" in m]
    assert claimed == [] and (row["state"], row["claimed_at"]) == ("done", None) and row["done_at"]
    assert get_messages(db, session.user_id) == [] and get_messages(db, other) == []
    assert len(dropped) == 1 and f"task {task_id}" in dropped[0] and f"user {row['user_id']}" in dropped[0]
    assert not any(TEXTS[language] in m for m in caplog.messages)


@given(st.sampled_from(["es", "en"]), st.timedeltas(min_value=timedelta(0), max_value=timedelta(days=10)))
@example("es", timedelta(seconds=300))
@example("en", timedelta(seconds=300, microseconds=1))
def test_reminder_text_rule_late_iff_more_than_five_minutes(language, offset):
    task = {"text": TEXTS[language], "language": language, "local_date": "2026-12-16", "local_time": "09:00", "due_at": "2026-12-16 14:00:00"}
    text = schedule.reminder_text(task, at(14, 0) + offset)

    if offset > timedelta(minutes=5):
        assert text == msg("task_late", language, weekday=WEEKDAY[language], time="09:00", text=TEXTS[language])
    else:
        assert text == msg("task_reminder", language, text=TEXTS[language])
    assert text.endswith(TEXTS[language])


@LANGUAGES
@pytest.mark.parametrize("case", ["a", "b", "c", "d", "e"])
def test_a_delivered_reminder_is_saved_and_joins_only_its_users_open_conversation(tmp_path, caplog, language, case):
    db, session = setup_user(tmp_path, language, key="42")
    user_id, other = session.user_id, create_user_with_channel(db, "Marco", "discord", "7")
    task_id, _, _ = add_task(db, user_id, TEXTS[language], at(14, 0))
    [task] = schedule.claim_due(db, "discord", at(14, 0, 30))
    text = schedule.reminder_text(task, at(14, 0, 30))
    entry = {"role": "user", "content": "hola"}
    session.conversation_history = [] if case == "b" else [dict(entry)]
    session.user_id = other if case == "d" else user_id
    sessions = {} if case == "c" else {("discord", "42"): session}
    if case == "e":
        delete_user_completely(db, user_id)

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        schedule.record_delivery(db, sessions, task, text, at(14, 0, 31))

    assert [m for m in caplog.messages if m.endswith(f"task {task_id} sent")] and not any(text in m for m in caplog.messages)
    if case == "e":
        assert session.conversation_history == [entry] and get_messages(db, user_id) == []
        assert store.finish_task(db, task_id, "2026-12-16 14:01:00", message=text) == (False, None)
        return
    saved = get_messages(db, user_id)[-1]
    assert (saved["role"], saved["content"]) == ("assistant", text)
    assert session.conversation_history == ([entry, {"role": "assistant", "content": text, "id": saved["id"]}] if case == "a" else [] if case == "b" else [entry])
    assert (row_of(db, task_id)["state"], row_of(db, task_id)["claimed_at"]) == ("done", None)


@LANGUAGES
def test_undoing_a_turn_keeps_a_reminder_appended_after_it(tmp_path, language):
    db, session = setup_user(tmp_path, language)
    system = {"role": "system", "content": "persona"}
    user_id_, assistant_id = save_message(db, session.user_id, "user", "hola"), save_message(db, session.user_id, "assistant", "hola, Lena")
    session.conversation_history = [system, {"role": "user", "content": "hola", "id": user_id_}, {"role": "assistant", "content": "hola, Lena", "id": assistant_id}]
    session.last_turn_message_ids = [user_id_, assistant_id]
    add_task(db, session.user_id, TEXTS[language], at(14, 0), key=session.key)
    [task] = schedule.claim_due(db, "discord", at(14, 0, 30))
    text = schedule.reminder_text(task, at(14, 0, 30))
    schedule.record_delivery(db, {(session.channel, session.key): session}, task, text, at(14, 0, 31))

    undo_last_turn(session, db)

    [kept] = get_messages(db, session.user_id)
    assert (kept["role"], kept["content"]) == ("assistant", text)
    assert session.conversation_history == [system, {"role": "assistant", "content": text, "id": kept["id"]}]


def utc(stamp):
    return datetime.fromisoformat(stamp + "+00:00")


REMINDERS = {"es": "⏰ Recordatorio: tomar la pastilla", "en": "⏰ Reminder: take the pill"}
SENDS = [
    ("America/Lima", NOW, "2026-12-16 08:00", {"days": ALL}, "2026-12-16 13:00:30", False, ("2026-12-17", "2026-12-17 13:00:00", 1, "active"), "next on 2026-12-17, 1 occurrence(s) counted"),
    ("America/Lima", NOW, "2026-12-17 08:00", {"days": ["mon", "thu"]}, "2026-12-17 13:00:30", False, ("2026-12-21", "2026-12-21 13:00:00", 1, "active"), "next on 2026-12-21, 1 occurrence(s) counted"),
    ("America/Lima", NOW, "2026-12-16 08:00", {"days": ALL, "times": 1}, "2026-12-16 13:00:30", False, ("2026-12-16", "2026-12-16 13:00:00", 1, "done"), "finished, 1 occurrence(s) counted"),
    ("America/Lima", NOW, "2026-12-16 08:00", {"days": ALL, "until": "2026-12-16"}, "2026-12-16 13:00:30", False, ("2026-12-16", "2026-12-16 13:00:00", 1, "done"), "finished, 1 occurrence(s) counted"),
    ("Europe/Berlin", BERLIN_NOW, "2027-03-27 08:00", {"days": ALL}, "2027-03-27 07:00:30", False, ("2027-03-28", "2027-03-28 06:00:00", 1, "active"), "next on 2027-03-28, 1 occurrence(s) counted"),
    ("America/Lima", NOW, "2026-12-16 09:00", INTERVAL, "2026-12-16 14:00:30", False, ("2026-12-16", "2026-12-16 14:45:00", 1, "active", "09:45"), "next on 2026-12-16, 1 occurrence(s) counted"),
    ("America/Lima", utc("2026-12-16 14:20:00"), "2026-12-16 09:00", {**INTERVAL, "window_end": "09:45"}, "2026-12-16 14:45:30", False, ("2026-12-17", "2026-12-17 14:00:00", 1, "active", "09:00"), "next on 2026-12-17, 1 occurrence(s) counted"),
    ("America/Lima", utc("2026-12-16 14:20:00"), "2026-12-16 09:00", {**INTERVAL, "window_end": "09:45", "for_days": 1}, "2026-12-16 14:45:30", False, ("2026-12-16", "2026-12-16 14:45:00", 1, "done", "09:45"), "finished, 1 occurrence(s) counted"),
    ("Europe/Berlin", BERLIN_NOW, "2027-03-28 01:30", {**INTERVAL, "window_end": "04:00"}, "2027-03-28 00:30:30", False, ("2027-03-28", "2027-03-28 01:00:00", 1, "active", "03:00"), "next on 2027-03-28, 1 occurrence(s) counted"),
    ("America/Lima", NOW, "2026-12-16 08:00", {"days": ALL}, "2026-12-16 13:00:30", True, ("2026-12-16", "2026-12-16 13:00:00", 0, "done"), "no longer active, left as it was"),
    ("America/Lima", NOW, "2026-12-16 08:00", {"days": ALL, "times": 1}, "2026-12-16 13:00:30", True, ("2026-12-16", "2026-12-16 13:00:00", 0, "done"), "no longer active, left as it was"),
]


@LANGUAGES
@pytest.mark.parametrize("zone, now, when, rule, claimed, cancelled, expected, journal", SENDS)
def test_a_recurring_task_sent_on_time_moves_to_its_next_occurrence_or_ends(tmp_path, caplog, language, zone, now, when, rule, claimed, cancelled, expected, journal):
    db, session = setup_user(tmp_path, language, zone, key="42")
    schedule.schedule_reminder(db, session, zone, {}, PILL[language], when, now=now, **rule)
    [task] = schedule.claim_due(db, "discord", utc(claimed))
    text = schedule.reminder_text(task, utc(claimed))
    with contextlib.closing(_connect(db)) as conn:
        if cancelled:
            conn.execute("UPDATE scheduled_tasks SET state='done', done_at='2026-12-16 13:00:40', claimed_at=NULL WHERE id=?", (task["id"],))
        else:
            conn.execute("UPDATE scheduled_tasks SET attempts=3 WHERE id=?", (task["id"],))
        conn.commit()
    before = len(get_messages(db, session.user_id))

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        schedule.record_delivery(db, {}, task, text, utc("2026-12-16 13:00:41"))

    row, saved = row_of(db, task["id"]), get_messages(db, session.user_id)
    assert text == REMINDERS[language] and len(saved) == before + 1 and (saved[-1]["role"], saved[-1]["content"]) == ("assistant", text)
    assert (row["local_date"], row["due_at"], row["occurrences"], row["state"], row["claimed_at"]) == (*expected[:4], None)
    assert "every_minutes" not in rule or row["local_time"] == expected[4]
    assert expected[3] != "active" or row["attempts"] == 0
    assert not cancelled or row["done_at"] == "2026-12-16 13:00:40"
    assert f"schedule: user {session.user_id} — task {task['id']} {journal}" in caplog.messages
    assert len([m for m in caplog.messages if "next on" in m or "finished" in m]) == (0 if cancelled else 1)
    assert not any(PILL[language] in m for m in caplog.messages)


LATE_DAYS = {"thu": ("jueves", "Thursday"), "fri": ("viernes", "Friday"), "sat": ("sábado", "Saturday")}
NEXT_SUNDAY = ("2026-12-20", "2026-12-20 13:00:00", 4, "active")
CATCH_UPS = [
    ("missed", {"days": ALL}, "2026-12-19 14:00:00", "sat", NEXT_SUNDAY, "next on 2026-12-20, 4 occurrence(s) counted"),
    ("on_time", {"days": ALL}, "2026-12-19 13:02:00", None, NEXT_SUNDAY, "next on 2026-12-20, 4 occurrence(s) counted"),
    ("times", {"days": ALL, "times": 3}, "2026-12-19 14:00:00", "fri", (None, None, 3, "done"), "finished, 3 occurrence(s) counted"),
    ("until", {"days": ALL, "until": "2026-12-17"}, "2026-12-19 14:00:00", "thu", (None, None, 2, "done"), "finished, 2 occurrence(s) counted"),
    ("sent_once", {"days": ALL, "times": 3}, "2026-12-19 14:00:00", "fri", (None, None, 3, "done"), "finished, 3 occurrence(s) counted"),
]


@LANGUAGES
@pytest.mark.parametrize("case, rule, claimed, late_day, expected, journal", CATCH_UPS)
def test_a_recurring_task_sends_only_its_latest_missed_occurrence_then_moves_on_or_ends(tmp_path, caplog, language, case, rule, claimed, late_day, expected, journal):
    db, session = setup_user(tmp_path, language, key="42")
    schedule.schedule_reminder(db, session, "America/Lima", {}, PILL[language], "2026-12-16 08:00", now=NOW, **rule)
    if case == "sent_once":
        [first] = schedule.claim_due(db, "discord", utc("2026-12-16 13:00:30"))
        schedule.record_delivery(db, {}, first, schedule.reminder_text(first, utc("2026-12-16 13:00:30")), utc("2026-12-16 13:00:31"))
        assert (row_of(db, first["id"])["local_date"], row_of(db, first["id"])["occurrences"]) == ("2026-12-17", 1)
    [task] = schedule.claim_due(db, "discord", utc(claimed))
    text = schedule.reminder_text(task, utc(claimed))
    expected_text = msg("task_reminder", language, text=PILL[language]) if late_day is None else msg("task_late", language, weekday=LATE_DAYS[late_day][language == "en"], time="08:00", text=PILL[language])
    if case == "missed":
        store.release_task(db, task["id"])
        assert (row_of(db, task["id"])["local_date"], row_of(db, task["id"])["due_at"], row_of(db, task["id"])["occurrences"]) == ("2026-12-16", "2026-12-16 13:00:00", 0)
        [task] = schedule.claim_due(db, "discord", utc(claimed))
        assert schedule.reminder_text(task, utc(claimed)) == text and task["local_date"] == "2026-12-19"
    before = len(get_messages(db, session.user_id))

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        schedule.record_delivery(db, {}, task, text, utc(claimed))

    row, saved = row_of(db, task["id"]), get_messages(db, session.user_id)
    sent = f"schedule: user {session.user_id} — task {task['id']} sent"
    assert text == expected_text and len(saved) == before + 1 and (saved[-1]["role"], saved[-1]["content"]) == ("assistant", text)
    assert (row["occurrences"], row["state"], row["claimed_at"]) == (expected[2], expected[3], None)
    assert expected[0] is None or (row["local_date"], row["due_at"]) == expected[:2]
    assert f"schedule: user {session.user_id} — task {task['id']} {journal}" in caplog.messages
    assert (sent in caplog.messages, f"{sent}, late" in caplog.messages) == (late_day is None, late_day is not None)
    assert not any(PILL[language] in m for m in caplog.messages)


@LANGUAGES
@pytest.mark.parametrize("times, late_day, expected, journal", [
    (None, "sat", ("2026-12-20", 4, "active"), "next on 2026-12-20, 4 occurrence(s) counted"),
    (2, "thu", (None, 2, "done"), "finished, 2 occurrence(s) counted"),
])
def test_a_suspended_users_recurring_task_sends_once_on_reactivation(tmp_path, caplog, language, times, late_day, expected, journal):
    db, session = setup_user(tmp_path, language, key="42")
    schedule.schedule_reminder(db, session, "America/Lima", {}, PILL[language], "2026-12-16 08:00", now=NOW, days=ALL, times=times)
    store.deactivate_user(db, session.user_id)
    assert schedule.claim_due(db, "discord", utc("2026-12-19 14:00:00")) == []
    store.reactivate_user(db, session.user_id)
    [task] = schedule.claim_due(db, "discord", utc("2026-12-19 14:00:00"))
    text = schedule.reminder_text(task, utc("2026-12-19 14:00:00"))

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        schedule.record_delivery(db, {}, task, text, utc("2026-12-19 14:00:00"))

    row = row_of(db, task["id"])
    assert text == msg("task_late", language, weekday=LATE_DAYS[late_day][language == "en"], time="08:00", text=PILL[language])
    assert (row["occurrences"], row["state"]) == expected[1:] and (expected[0] is None or row["local_date"] == expected[0])
    assert f"schedule: user {session.user_id} — task {task['id']} {journal}" in caplog.messages
    assert [m["role"] for m in get_messages(db, session.user_id)] == ["assistant"]


LATE_ONE_OFF = {
    "es": "⏰ Recordatorio (era para el miércoles a las 09:00; estuve fuera de servicio): llamar al banco",
    "en": "⏰ Reminder (due Wednesday at 09:00; I was offline): call the bank",
}


@LANGUAGES
def test_a_zone_change_recomputes_every_active_task_and_a_past_one_is_sent_late(tmp_path, caplog, language):
    db, session = setup_user(tmp_path, language)
    schedule.schedule_reminder(db, session, "America/Lima", {}, TEXTS[language], "2026-12-16 09:00", now=NOW)
    schedule.schedule_reminder(db, session, "America/Lima", {}, PILL[language], "2026-12-16 08:00", now=NOW, days=ALL)

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        assert schedule.reschedule_for_zone(db, session.user_id, "Asia/Kolkata") == 2
        assert schedule.reschedule_for_zone(db, session.user_id, "Asia/Kolkata") == 2

    rows = rows_of(db, session.user_id)
    assert [(r["due_at"], r["local_date"], r["local_time"]) for r in rows] == [
        ("2026-12-16 03:30:00", "2026-12-16", "09:00"), ("2026-12-16 02:30:00", "2026-12-16", "08:00")]
    assert f"schedule: user {session.user_id} — 2 active task(s) recomputed for the new zone" in caplog.messages
    assert not any(TEXTS[language] in m or PILL[language] in m for m in caplog.messages)
    claimed = schedule.claim_due(db, "discord", utc("2026-12-16 04:00:00"))
    assert len(claimed) == 2
    one_off = next(t for t in claimed if t["text"] == TEXTS[language])
    assert schedule.reminder_text(one_off, utc("2026-12-16 04:00:00")) == LATE_ONE_OFF[language]

    _, other = setup_user(tmp_path, language, name="Ivan", key="key-2")
    schedule.schedule_reminder(db, other, "America/Lima", {}, PILL[language], "2026-12-16 08:00", now=NOW, days=ALL)
    [task] = schedule.claim_due(db, "discord", utc("2026-12-16 13:00:30"), key="key-2")
    store.update_user_profile(db, other.user_id, timezone="Europe/Berlin")
    schedule.reschedule_for_zone(db, other.user_id, "Europe/Berlin")
    schedule.record_delivery(db, {}, task, schedule.reminder_text(task, utc("2026-12-16 13:00:30")), utc("2026-12-16 13:00:31"))
    row = row_of(db, task["id"])
    assert (row["local_date"], row["due_at"]) == ("2026-12-17", "2026-12-17 07:00:00")


PLANTS = {"es": "regar las plantas", "en": "water the plants"}
TRASH = {"es": "sacar la basura", "en": "take out the trash"}


@LANGUAGES
@pytest.mark.parametrize("case, zone, hour", [("lima", "America/Lima", "09"), ("berlin", "Europe/Berlin", "15"), ("none", "America/Lima", "09")])
def test_list_tasks_shows_only_the_users_active_tasks_in_their_local_time(tmp_path, caplog, language, case, zone, hour):
    db, session = setup_user(tmp_path, language, key="42")
    _, other = setup_user(tmp_path, language, name="Ivan", key="key-2")
    rule = dict(max_active=50)
    one = add_task(db, session.user_id, TEXTS[language], at(14, 0))[0]
    weekly = add_scheduled_task(db, session.user_id, PILL[language], "discord", "42", "2026-12-17", "09:00", "2026-12-17 14:00:00", days="mon,thu", until_date="2027-01-31", **rule)[0]
    daily = add_scheduled_task(db, session.user_id, PLANTS[language], "discord", "42", "2026-12-18", "09:00", "2026-12-18 14:00:00", days=",".join(ALL), times=10, **rule)[0]
    done = add_task(db, session.user_id, OTHER_TEXTS[language], at(15, 0))[0]
    add_task(db, other.user_id, TRASH[language], at(14, 0), key="key-2")
    with contextlib.closing(_connect(db)) as conn:
        conn.execute("UPDATE scheduled_tasks SET occurrences=3 WHERE id=?", (daily,))
        for task_id in [done] + ([one, weekly, daily] if case == "none" else []):
            conn.execute("UPDATE scheduled_tasks SET state='done', done_at='2026-12-14 10:00:00' WHERE id=?", (task_id,))
        conn.commit()

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        result = schedule.list_tasks(db, session.user_id, zone, now=NOW)

    header = f"Active tasks: 3 of 50. Times are the user's local time ({zone})."
    assert result == "The user has no active tasks." if case == "none" else result == "\n".join([
        header,
        f"[{one}] {TEXTS[language]} — next: 2026-12-16 {hour}:00 Wednesday; once",
        f"[{weekly}] {PILL[language]} — next: 2026-12-17 {hour}:00 Thursday; on Mondays and Thursdays, until 2027-01-31 inclusive",
        f"[{daily}] {PLANTS[language]} — next: 2026-12-18 {hour}:00 Friday; every day, 10 times in all, 3 already sent"])
    assert case == "none" or f"schedule: user {session.user_id} — listed 3 active task(s)" in caplog.messages
    assert not any(text in m for text in (TEXTS[language], PILL[language], PLANTS[language], TRASH[language]) for m in caplog.messages)


BROKEN = {"es": "regar\nlas\r\nplantas el\tviernes", "en": "water\nthe\r\nplants on\tFriday"}
ONE_LINE = {"es": "regar las plantas el viernes", "en": "water the plants on Friday"}


@LANGUAGES
def test_list_tasks_names_a_task_due_at_or_before_now_as_overdue_and_lists_each_text_on_one_line(tmp_path, language):
    db, session = setup_user(tmp_path, language, key="42")
    late = add_task(db, session.user_id, TEXTS[language], at(13, 0))[0]
    edge = add_scheduled_task(db, session.user_id, PILL[language], "discord", "42", "2026-12-16", "09:00", "2026-12-16 14:00:00", days=",".join(ALL), max_active=50)[0]
    broken = add_task(db, session.user_id, BROKEN[language], at(15, 0))[0]

    result = schedule.list_tasks(db, session.user_id, "America/Lima", now=at(14, 0))

    lines = result.splitlines()
    assert len(lines) == 4
    assert lines[1:] == [
        f"[{late}] {TEXTS[language]} — overdue since 2026-12-16 08:00 Wednesday, awaiting delivery; once",
        f"[{edge}] {PILL[language]} — overdue since 2026-12-16 09:00 Wednesday, awaiting delivery; every day",
        f"[{broken}] {ONE_LINE[language]} — next: 2026-12-16 10:00 Wednesday; once"]
    assert [row["text"] for row in rows_of(db) if row["id"] == broken] == [BROKEN[language]]


@given(st.text())
@example("a b\x85c\x1ed")
@example("  \n ")
def test_one_line_rule_has_no_line_break_and_keeps_its_words(text):
    result = schedule._one_line(text)
    assert len(result.splitlines()) <= 1 and result == result.strip() and "  " not in result
    assert result.split() == text.split()


@LANGUAGES
@pytest.mark.parametrize("case", ["own", "other", "done", "missing", "huge"])
def test_cancel_task_marks_only_the_users_own_active_task_done(tmp_path, caplog, language, case):
    db, session = setup_user(tmp_path, language, key="42")
    ivan = create_user_with_channel(db, "Ivan", "discord", "7")
    own = add_task(db, session.user_id, TEXTS[language], at(14, 0))[0]
    theirs = add_task(db, ivan, TRASH[language], at(14, 0), key="7")[0]
    done = add_task(db, session.user_id, OTHER_TEXTS[language], at(15, 0))[0]
    with contextlib.closing(_connect(db)) as conn:
        conn.execute("UPDATE scheduled_tasks SET state='done', done_at='2026-12-14 10:00:00' WHERE id=?", (done,))
        conn.commit()
    schedule.claim_due(db, "discord", at(14, 0))
    before = rows_of(db)
    assert row_of(db, theirs)["state"] == "active"
    target = {"own": own, "other": theirs, "done": done, "missing": 999, "huge": 2**63}[case]

    with caplog.at_level(logging.INFO, logger="core.schedule"):
        result = schedule.cancel_task(db, session.user_id, target, now=NOW)

    after = rows_of(db)
    if case == "own":
        assert result == f"Cancelled task [{own}]. It will not be sent."
        assert [(r["id"], r["state"], r["done_at"], r["claimed_at"]) for r in after if r not in before] == [(own, "done", "2026-12-15 15:00:00", None)]
        assert len(after) == len(before)
        assert f"schedule: user {session.user_id} — task {own} cancelled" in caplog.messages
    else:
        assert result == f"No active task with id {target}." and after == before
        assert f"schedule: user {session.user_id} — cancel refused, no active task {target}" in caplog.messages
    if case == "other":
        assert store.cancel_scheduled_task(db, ivan, own, "2026-12-15 15:00:00") is False and rows_of(db) == after
    assert not any(TEXTS[language] in m or TRASH[language] in m for m in caplog.messages)


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), DAYS, st.integers(1, 200), st.integers(0, 199))
@example(date(2027, 1, 4), "mon", 5, 2)
def test_last_for_times_rule_is_the_date_of_the_last_send_left(start, days, times, made):
    assume(made < times)
    first, _ = schedule._find_occurrence(start, "12:00", days, "UTC")
    reached = first
    for _ in range(times - made - 1):
        reached, _ = schedule.next_occurrence(reached, "12:00", days, "UTC")
    assert schedule._last_for_times(first, days, times, made) == reached


@LANGUAGES
def test_a_weekly_series_asked_again_after_two_sends_ends_on_its_last_send_and_the_recount_agrees(tmp_path, language):
    db, session = setup_user(tmp_path, language)
    schedule.schedule_reminder(db, session, "America/Lima", {}, text=PILL[language], when="2026-12-21 08:00", days=["mon"], times=5, now=utc("2026-12-20 13:00:00"))
    for stamp in ("2026-12-21 13:00:30", "2026-12-28 13:00:30"):
        (task,) = schedule.claim_due(db, "discord", utc(stamp))
        schedule.record_delivery(db, {}, task, schedule.reminder_text(task, utc(stamp)), utc(stamp))
    now, confirmations = utc("2026-12-30 13:00:00"), {}

    result = schedule.schedule_reminder(db, session, "America/Lima", confirmations, text=PILL[language], when="2027-01-04 08:00", days=["mon"], times=5, now=now)

    (row,) = rows_of(db, session.user_id)
    expected = (SERIES_ES.format("los lunes a las 08:00, del lunes 4 al lunes 18 de enero."), SERIES_EN.format("on Mondays at 08:00, from Monday, January 4 to Monday, January 18."))[language == "en"]
    assert row["occurrences"] == 2 and result.startswith(f"Already scheduled as task [{row['id']}]")
    assert confirmations == {row["id"]: expected}
    schedule.recount_confirmations(db, session.user_id, language, "America/Lima", confirmations, now=now)
    assert confirmations == {row["id"]: expected}
