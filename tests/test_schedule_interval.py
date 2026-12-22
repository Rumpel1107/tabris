import contextlib
import logging
import sqlite3
from datetime import date, timedelta

import pytest
from hypothesis import assume, example, given, strategies as st
from zoneinfo import ZoneInfo

import core.schedule as schedule
from core.db import _connect, add_scheduled_task, advance_task, claim_due_tasks, finish_task
from core.strings import msg
from tests.test_schedule import ALL, CLOCK, DAYS, EVERY, NOT_SCHEDULED, NOW, OTHER_TEXTS, PILL, SERIES_EN, SERIES_ES, WEEK, ZONES, row_of, rows_of, setup_user, utc

PREFIX = {"es": "de lunes a viernes, cada 45 minutos de 09:00 a 19:30, ", "en": "Monday to Friday, every 45 minutes from 09:00 to 19:30, "}
ASK = {"days": WEEK, "every_minutes": 45, "window_end": "20:00", "for_days": 14}


def minutes(clock):
    return int(clock[:2]) * 60 + int(clock[3:])


def exists(day, clock, zone_name):
    return schedule.occurrence_due(day, clock, zone_name).astimezone(ZoneInfo(zone_name)).strftime("%Y-%m-%d %H:%M") == f"{day} {clock}"


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), st.integers(1, 240), st.integers(0, 1380), st.integers(1, 6), DAYS, st.sampled_from(ZONES))
@example(date(2027, 3, 28), 1, 118, 4, EVERY, "Europe/Berlin")
@example(date(2027, 3, 28), 45, 90, 4, EVERY, "Europe/Berlin")
@example(date(2026, 10, 25), 30, 60, 6, EVERY, "Europe/Berlin")
def test_walking_a_window_gives_only_grid_times_in_order_and_skips_none_that_exist(start, every, first, steps, days, zone_name):
    clock = f"{first // 60:02d}:{first % 60:02d}"
    end = min(1439, first + every * steps)
    grid = schedule.grid_times(every, clock, f"{end // 60:02d}:{end % 60:02d}")
    assume(len(grid) >= 2)
    window, zone, chosen = (every, clock, grid[-1]), ZoneInfo(zone_name), {ALL.index(name) for name in days.split(",")}
    day, due = schedule._find_occurrence(start, clock, days, zone_name, window)
    found = []
    for _ in range(30):
        local = due.astimezone(zone)
        assert local.strftime("%H:%M") in grid and local.date() == day and day.weekday() in chosen
        found.append((day, local.strftime("%H:%M"), due))
        day, due = schedule.next_occurrence(day, found[-1][1], days, zone_name, window)
    assert all(a[2] < b[2] for a, b in zip(found, found[1:])) and len({(d, t) for d, t, _ in found}) == 30
    for (first_day, first_time, _), (last_day, last_time, _) in zip(found, found[1:]):
        between = [(first_day + timedelta(days=n), g) for n in range((last_day - first_day).days + 1) for g in grid]
        assert not [1 for d, g in between if d.weekday() in chosen and (first_day, first_time) < (d, g) < (last_day, last_time) and exists(d, g, zone_name)]


@given(st.integers(1, 1440), CLOCK, CLOCK)
def test_grid_times_rule_steps_from_the_start_and_stops_at_the_end(every, first, last):
    grid = schedule.grid_times(every, first, last)
    assert [minutes(g) for g in grid] == [minutes(first) + k * every for k in range(len(grid))]
    assert all(minutes(g) <= minutes(last) for g in grid)
    assert minutes(first) + len(grid) * every > minutes(last)


@pytest.mark.parametrize("every, first, last, expected_last", [(45, "09:00", "20:00", "19:30"), (60, "09:00", "21:00", "21:00")])
def test_grid_times_examples_end_at_the_last_step_not_past_the_window(every, first, last, expected_last):
    assert schedule.grid_times(every, first, last)[-1] == expected_last


def ask(db, session, language, now, **rule):
    arguments = {"text": PILL[language], "when": "2026-12-16 09:00", **ASK, **rule}
    confirmations = {}
    result = schedule.schedule_reminder(db, session, "America/Lima", confirmations, now=now, **arguments)
    return result, confirmations


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("now, when, first, until, tail_es, tail_en", [
    ("2026-12-16 15:40:00", "2026-12-16 09:00", ("2026-12-16", "11:15", "2026-12-16 16:15:00"), "2026-12-29",
     "del miércoles 16 al martes 29 de diciembre.", "from Wednesday, December 16 to Tuesday, December 29."),
    ("2026-12-17 01:00:00", "2026-12-16 09:00", ("2026-12-17", "09:00", "2026-12-17 14:00:00"), "2026-12-30",
     "del jueves 17 al miércoles 30 de diciembre.", "from Thursday, December 17 to Wednesday, December 30."),
    ("2026-12-19 13:00:00", "2026-12-19 09:00", ("2026-12-21", "09:00", "2026-12-21 14:00:00"), "2027-01-03",
     "del lunes 21 de diciembre al viernes 1 de enero.", "from Monday, December 21 to Friday, January 1."),
])
def test_an_interval_task_asked_after_its_window_opened_starts_at_the_next_grid_time_ahead(tmp_path, language, now, when, first, until, tail_es, tail_en):
    db, session = setup_user(tmp_path, language)

    result, confirmations = ask(db, session, language, utc(now), when=when)

    (row,) = rows_of(db, session.user_id)
    assert result.startswith(f"Scheduled task [{row['id']}] ")
    assert (row["local_date"], row["local_time"], row["due_at"], row["until_date"]) == (*first, until)
    assert (row["every_minutes"], row["window_start"], row["window_end"]) == (45, "09:00", "19:30")
    expected = (SERIES_ES.format(PREFIX["es"] + tail_es), SERIES_EN.format(PREFIX["en"] + tail_en))[language == "en"]
    assert confirmations == {row["id"]: expected}
    assert schedule.claim_due(db, "discord", utc(now)) == []


@pytest.mark.parametrize("language", ["es", "en"])
def test_the_same_interval_task_asked_again_stores_nothing_and_a_different_one_is_new(tmp_path, language):
    db, session = setup_user(tmp_path, language)
    first, shown = ask(db, session, language, utc("2026-12-16 13:00:00"))
    (row,) = rows_of(db, session.user_id)
    again, same = ask(db, session, language, utc("2026-12-16 13:00:00"))
    for stamp in ("14:00:30", "14:45:30", "15:30:30"):
        (task,) = schedule.claim_due(db, "discord", utc("2026-12-16 " + stamp))
        schedule.record_delivery(db, {}, task, schedule.reminder_text(task, utc("2026-12-16 " + stamp)), utc("2026-12-16 " + stamp))
    start = f"Already scheduled as task [{row['id']}] repeating every 45 minutes from 09:00 to 19:30 on mon,tue,wed,thu,fri"
    assert again.startswith(start) and same == shown and len(rows_of(db)) == 1
    for rule in ({}, {"window_end": "19:30", "days": WEEK[::-1]}):
        result, same = ask(db, session, language, utc("2026-12-16 15:40:00"), **rule)
        assert result.startswith(start) and same == shown and len(rows_of(db)) == 1
    later, _ = ask(db, session, language, utc("2026-12-17 13:00:00"), when="2026-12-17 09:00")
    assert later.startswith(start) and "2026-12-16 19:30 local time is sent now, late, then next on 2026-12-17 09:00 local time, until 2026-12-29; nothing new was stored. " in later and len(rows_of(db)) == 1
    new = [{"every_minutes": 30, "window_end": "19:30"}, {"days": WEEK[:4]}, {"text": OTHER_TEXTS[language]}, {"when": "2026-12-16 09:45"},
           {"when": "2026-12-16 11:15", "every_minutes": None, "window_end": None}]
    for number, rule in enumerate(new, start=2):
        result, _ = ask(db, session, language, utc("2026-12-16 15:40:00"), **rule)
        assert result.startswith("Scheduled task [") and len(rows_of(db)) == number


def deliver(db, at):
    (task,) = schedule.claim_due(db, "discord", at)
    text = schedule.reminder_text(task, at)
    schedule.record_delivery(db, {}, task, text, at)
    return task, text


def drive(db, task_id):
    sent = []
    while row_of(db, task_id)["state"] == "active":
        sent.append(deliver(db, utc(row_of(db, task_id)["due_at"]) + timedelta(seconds=30))[0])
    return [(task["local_date"], task["local_time"]) for task in sent]


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("now, rule, sends, tail_es, tail_en, result_tail", [
    ("2026-12-20 13:00:00", {"when": "2026-12-21 09:00", "days": ["tue", "mon"], "every_minutes": 60, "window_end": "11:00", "times": 5, "for_days": None},
     [("2026-12-21", "09:00"), ("2026-12-21", "10:00"), ("2026-12-21", "11:00"), ("2026-12-22", "09:00"), ("2026-12-22", "10:00")],
     "los lunes y martes, cada hora de 09:00 a 11:00, del lunes 21 al martes 22 de diciembre.", "on Mondays and Tuesdays, every hour from 09:00 to 11:00, from Monday, December 21 to Tuesday, December 22.",
     "repeating every 60 minutes from 09:00 to 11:00 on mon,tue, first on 2026-12-21 09:00 local time, 5 times. The code adds the confirmation to your reply."),
    ("2026-12-16 15:40:00", {"for_days": None, "times": 5},
     [("2026-12-16", "11:15"), ("2026-12-16", "12:00"), ("2026-12-16", "12:45"), ("2026-12-16", "13:30"), ("2026-12-16", "14:15")],
     "el miércoles 16 de diciembre, cada 45 minutos de 09:00 a 19:30.", "on Wednesday, December 16, every 45 minutes from 09:00 to 19:30.", None),
    ("2026-12-20 13:00:00", {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 5, "times": 6, "for_days": None, "window_end": None},
     [("2026-12-20", f"10:{minute:02d}") for minute in range(0, 30, 5)],
     "el domingo 20 de diciembre, cada 5 minutos de 10:00 a 10:25.", "on Sunday, December 20, every 5 minutes from 10:00 to 10:25.",
     "repeating every 5 minutes from 10:00 to 10:25 on sun, first on 2026-12-20 10:00 local time, 6 times. The code adds the confirmation to your reply."),
    ("2026-12-20 13:00:00", {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 1, "times": 3, "for_days": None, "window_end": None},
     [("2026-12-20", "10:00"), ("2026-12-20", "10:01"), ("2026-12-20", "10:02")],
     "el domingo 20 de diciembre, cada minuto de 10:00 a 10:02.", "on Sunday, December 20, every minute from 10:00 to 10:02.", None),
])
def test_an_interval_task_with_times_sends_that_many_grid_times_then_ends(tmp_path, language, now, rule, sends, tail_es, tail_en, result_tail):
    db, session = setup_user(tmp_path, language)

    result, confirmations = ask(db, session, language, utc(now), **rule)

    (row,) = rows_of(db, session.user_id)
    assert result_tail is None or result == f"Scheduled task [{row['id']}] {result_tail}"
    assert confirmations == {row["id"]: (SERIES_ES.format(tail_es), SERIES_EN.format(tail_en))[language == "en"]}
    assert drive(db, row["id"]) == sends
    assert (row_of(db, row["id"])["state"], row_of(db, row["id"])["occurrences"]) == ("done", len(sends))


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), st.integers(1, 240), st.integers(0, 1380), st.integers(1, 6), DAYS, st.sampled_from(ZONES), st.integers(1, 200))
@example(date(2027, 3, 28), 1, 118, 4, EVERY, "Europe/Berlin", 6)
@example(date(2027, 3, 28), 30, 60, 6, "sun,mon", "Europe/Berlin", 6)
@example(date(2027, 3, 7), 60, 60, 2, "sun", "Europe/Berlin", 15)
def test_last_for_interval_times_rule_is_the_date_of_the_times_th_send(start, every, first, steps, days, zone_name, times):
    clock = f"{first // 60:02d}:{first % 60:02d}"
    end = min(1439, first + every * steps)
    grid = schedule.grid_times(every, clock, f"{end // 60:02d}:{end % 60:02d}")
    assume(len(grid) >= 2)
    window = (every, clock, grid[-1])
    first_day, due = schedule._find_occurrence(start, clock, days, zone_name, window)
    first_time = hhmm = due.astimezone(ZoneInfo(zone_name)).strftime("%H:%M")
    reached = first_day
    for _ in range(times - 1):
        reached, due = schedule.next_occurrence(reached, hhmm, days, zone_name, window)
        hhmm = due.astimezone(ZoneInfo(zone_name)).strftime("%H:%M")
    assert schedule._last_for_interval_times(first_day, first_time, days, zone_name, window, times) == reached


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("rule, delivered, claim, late, state, occurrences, position", [
    ({}, ("14:00:30", "14:45:30", "15:30:30", "16:15:30"), "19:50:00", "14:15", "active", 8, ("2026-12-16", "15:00", "2026-12-16 20:00:00")),
    ({"for_days": None, "times": 3}, ("14:00:30",), "16:00:00", "10:30", "done", 3, None),
])
def test_an_interval_task_back_from_downtime_sends_only_its_latest_missed_time(tmp_path, language, rule, delivered, claim, late, state, occurrences, position):
    db, session = setup_user(tmp_path, language)
    ask(db, session, language, utc("2026-12-16 13:00:00"), **rule)
    for stamp in delivered:
        deliver(db, utc("2026-12-16 " + stamp))

    _, text = deliver(db, utc("2026-12-16 " + claim))

    (row,) = rows_of(db, session.user_id)
    assert text == msg("task_late", language, weekday=("miércoles", "Wednesday")[language == "en"], time=late, text=PILL[language])
    assert (row["state"], row["occurrences"]) == (state, occurrences)
    if position:
        assert (row["local_date"], row["local_time"], row["due_at"]) == position
        assert deliver(db, utc("2026-12-16 20:00:30"))[1] == msg("task_reminder", language, text=PILL[language])


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("case", ["spring", "autumn"])
def test_a_skipped_spring_time_is_not_a_send_and_a_repeated_autumn_time_is_sent_once(tmp_path, language, case):
    db, session = setup_user(tmp_path, language, "Europe/Berlin")
    spring = case == "spring"
    now, when, days, end = ("2027-03-27 12:00:00", "2027-03-28 01:00", ["sun", "mon"], {"times": 6}) if spring else ("2026-10-24 12:00:00", "2026-10-25 01:00", ALL, {"for_days": 1})
    confirmations = {}
    schedule.schedule_reminder(db, session, "Europe/Berlin", confirmations, text=PILL[language], when=when, now=utc(now), days=days, every_minutes=30, window_end="04:00", **end)
    (row,) = rows_of(db, session.user_id)
    if spring:
        sends = [("2027-03-28", "01:00"), ("2027-03-28", "01:30"), ("2027-03-28", "03:00"), ("2027-03-28", "03:30"), ("2027-03-28", "04:00"), ("2027-03-29", "01:00")]
        assert drive(db, row["id"]) == sends and row_of(db, row["id"])["occurrences"] == 6 and row_of(db, row["id"])["state"] == "done"
        tail = ("los lunes y domingos, cada 30 minutos de 01:00 a 04:00, del domingo 28 al lunes 29 de marzo.", "on Mondays and Sundays, every 30 minutes from 01:00 to 04:00, from Sunday, March 28 to Monday, March 29.")
        assert confirmations == {row["id"]: (SERIES_ES.format(tail[0]), SERIES_EN.format(tail[1]))[language == "en"]}
        return
    deliver(db, utc("2026-10-24 23:00:30"))
    deliver(db, utc("2026-10-24 23:30:30"))
    assert deliver(db, utc("2026-10-25 01:05:00"))[1] == msg("task_late", language, weekday=("domingo", "Sunday")[language == "en"], time="02:30", text=PILL[language])
    assert (row_of(db, row["id"])["local_time"], row_of(db, row["id"])["due_at"]) == ("03:00", "2026-10-25 02:00:00")
    assert schedule.claim_due(db, "discord", utc("2026-10-25 01:35:00")) == []


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("rule, state, position", [
    ({}, "active", ("2027-03-28", "03:00", "2027-03-28 01:00:00")),
    ({"window_end": "02:30"}, "active", ("2027-03-29", "02:00", "2027-03-29 00:00:00")),
    ({"window_end": "02:30", "for_days": 1}, "done", None),
])
def test_a_city_change_keeps_an_interval_tasks_next_time_on_its_grid(tmp_path, language, rule, state, position):
    db, session = setup_user(tmp_path, language)
    ask(db, session, language, utc("2027-03-27 12:00:00"), **{"when": "2027-03-28 02:00", "days": ALL, "every_minutes": 30, "window_end": "04:00", "for_days": None, **rule})
    (row,) = rows_of(db, session.user_id)

    schedule.reschedule_for_zone(db, session.user_id, "Europe/Berlin", now=utc("2027-03-27 12:00:00"))

    moved = row_of(db, row["id"])
    assert moved["state"] == state and (position is None or (moved["local_date"], moved["local_time"], moved["due_at"]) == position)
    assert state == "active" or schedule.claim_due(db, "discord", utc("2027-03-29 00:00:30")) == []


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("days, shown", [
    (WEEK, "mon–fri"), (["wed", "mon"], "mon,wed"), (["fri", "mon", "tue", "wed"], "mon,tue,wed,fri"), (ALL, "mon–sun"),
])
def test_list_tasks_shows_an_interval_tasks_rule_and_one_cancel_ends_it(tmp_path, language, days, shown):
    db, session = setup_user(tmp_path, language)
    ask(db, session, language, utc("2026-12-16 13:00:00"), days=days)
    (row,) = rows_of(db, session.user_id)

    listed = schedule.list_tasks(db, session.user_id, "America/Lima", now=utc("2026-12-16 13:00:00"))

    assert f"[{row['id']}] {PILL[language]} — next: 2026-12-16 09:00 Wednesday; every 45 min 09:00–19:30 on {shown}, until 2026-12-29 inclusive" in listed
    assert schedule.cancel_task(db, session.user_id, row["id"]).startswith("Cancelled task [")
    assert row_of(db, row["id"])["state"] == "done" and schedule.claim_due(db, "discord", utc("2026-12-16 14:00:30")) == []


@pytest.mark.parametrize("language", ["es", "en"])
def test_an_interval_task_asked_again_after_its_row_was_finished_still_answers(tmp_path, monkeypatch, language):
    db, session = setup_user(tmp_path, language)
    _, shown = ask(db, session, language, utc("2026-12-16 13:00:00"))
    monkeypatch.setattr(schedule, "get_active_tasks", lambda *args, **kwargs: [])

    again, same = ask(db, session, language, utc("2026-12-16 13:00:00"))

    (row,) = rows_of(db, session.user_id)
    assert again.startswith(f"Already scheduled as task [{row['id']}] repeating every 45 minutes from 09:00 to 19:30 on mon,tue,wed,thu,fri, next on 2026-12-16 09:00 local time, until 2026-12-29")
    assert same == shown and len(rows_of(db)) == 1


EVERYDAY = {"days": ALL, "every_minutes": 45, "window_end": "19:30"}
SUNDAY_TAIL = {"es": "todos los días, cada 45 minutos de 09:00 a 19:30, del domingo 20 al martes 29 de diciembre.", "en": "every day, every 45 minutes from 09:00 to 19:30, from Sunday, December 20 to Tuesday, December 29."}


def put(db, session, language, now, zone="America/Lima", **rule):
    confirmations = {}
    result = schedule.schedule_reminder(db, session, zone, confirmations, text=PILL[language], now=now, **rule)
    return result, confirmations


@pytest.mark.parametrize("language", ["es", "en"])
def test_guard_an_interval_task_asked_again_on_a_later_day_names_only_what_is_left(tmp_path, language):
    db, session = setup_user(tmp_path, language)
    put(db, session, language, utc("2026-12-16 13:00:00"), when="2026-12-16 09:00", until="2026-12-29", **EVERYDAY)
    with contextlib.closing(_connect(db)) as conn, conn:
        conn.execute("UPDATE scheduled_tasks SET local_date='2026-12-20', local_time='09:00', due_at='2026-12-20 14:00:00', occurrences=60")
    (before,) = rows_of(db, session.user_id)

    result, confirmations = put(db, session, language, utc("2026-12-20 13:00:00"), when="2026-12-20 09:00", until="2026-12-31", **EVERYDAY)

    assert rows_of(db, session.user_id) == [before] and before["until_date"] == "2026-12-29"
    assert "next on 2026-12-20 09:00 local time, until 2026-12-29; nothing new was stored." in result
    assert confirmations == {before["id"]: (SERIES_ES, SERIES_EN)[language == "en"].format(SUNDAY_TAIL[language])}


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("store, again, now, tail, once", [
    ({"until": "2026-12-29"}, {"until": "2026-12-29"}, "2026-12-20 16:05:00",
     "2026-12-20 10:30 local time is sent now, late, then next on 2026-12-20 11:15 local time, until 2026-12-29", False),
    ({"until": "2026-12-29"}, {"until": "2026-12-29"}, "2026-12-20 15:33:00",
     "2026-12-20 10:30 local time is sent now, then next on 2026-12-20 11:15 local time, until 2026-12-29", False),
    ({"times": 3}, {"times": 3}, "2026-12-20 16:05:00", "2026-12-20 10:30 local time is sent now, late, the last send, 3 times", True),
    ({"until": "2026-12-20"}, {"until": "2026-12-21"}, "2026-12-21 00:31:00", "2026-12-20 19:30 local time is sent now, the last send, until 2026-12-20", True),
])
def test_an_interval_task_asked_again_after_a_downtime_names_its_latest_missed_time_as_sent_now(tmp_path, language, store, again, now, tail, once):
    db, session = setup_user(tmp_path, language)
    put(db, session, language, utc("2026-12-20 13:00:00"), when="2026-12-20 09:00", **EVERYDAY, **store)
    (before,) = rows_of(db, session.user_id)

    result, confirmations = put(db, session, language, utc(now), when="2026-12-20 09:00", **EVERYDAY, **again)

    head = f"Already scheduled as task [{before['id']}] repeating every 45 minutes from 09:00 to 19:30 on mon,tue,wed,thu,fri,sat,sun, "
    assert result == head + tail + "; nothing new was stored. The code adds the confirmation to your reply."
    assert rows_of(db, session.user_id) == [before] and "09:00 local time" not in result
    once_text = msg("task_interval_once_confirmation", language, text=PILL[language], date=schedule.format_day(date(2026, 12, 20), language),
                    interval=msg("task_every_minutes", language, minutes=45), start="09:00", end="19:30", count=1, limit=50)
    assert confirmations == {before["id"]: once_text if once else (SERIES_ES, SERIES_EN)[language == "en"].format(SUNDAY_TAIL[language])}


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), st.integers(1, 240), st.integers(0, 1380), st.integers(1, 6), DAYS, st.sampled_from(ZONES), st.integers(0, 20))
@example(date(2027, 3, 28), 1, 118, 4, EVERY, "Europe/Berlin", 0)
@example(date(2027, 3, 26), 15, 120, 3, EVERY, "Europe/Berlin", 2)
@example(date(2027, 9, 4), 10, 0, 3, EVERY, "America/Santiago", 1)
def test_last_for_until_with_a_window_rule_is_the_last_day_with_a_send(start, every, first, steps, days, zone_name, extra):
    clock, closing = (f"{m // 60:02d}:{m % 60:02d}" for m in (first, min(1439, first + every * steps)))
    grid = schedule.grid_times(every, clock, closing)
    assume(len(grid) >= 2)
    window = (every, clock, grid[-1])
    first_day, due = schedule._find_occurrence(start, clock, days, zone_name, window)
    until = first_day + timedelta(days=extra)
    reached, hhmm = first_day, due.astimezone(ZoneInfo(zone_name)).strftime("%H:%M")
    while True:
        day, due = schedule.next_occurrence(reached, hhmm, days, zone_name, window)
        if day > until:
            break
        reached, hhmm = day, due.astimezone(ZoneInfo(zone_name)).strftime("%H:%M")
    assert schedule._last_for_until(first_day, until, clock, days, zone_name, window) == reached


GAP = {"es": "todos los días, cada 15 minutos de 02:00 a 02:45, del viernes 26 al {}.", "en": "every day, every 15 minutes from 02:00 to 02:45, from Friday, March 26 to {}."}


def berlin(db, session, language, **end):
    return put(db, session, language, utc("2027-03-25 12:00:00"), "Europe/Berlin", when="2027-03-26 02:00", days=ALL, every_minutes=15, window_end="02:45", **end)


@pytest.mark.parametrize("language", ["es", "en"])
def test_an_interval_series_until_a_day_wholly_in_the_spring_gap_ends_the_day_before(tmp_path, language):
    db, session = setup_user(tmp_path, language, "Europe/Berlin")

    _, confirmations = berlin(db, session, language, until="2027-03-28")

    expected = (SERIES_ES, SERIES_EN)[language == "en"].format(GAP[language].format(("sábado 27 de marzo", "Saturday, March 27")[language == "en"]))
    (task_id,) = confirmations
    assert confirmations == {task_id: expected}
    schedule.recount_confirmations(db, session.user_id, language, "Europe/Berlin", confirmations, now=utc("2027-03-25 12:00:00"))
    assert confirmations == {task_id: expected}


@pytest.mark.parametrize("language", ["es", "en"])
def test_guard_an_interval_times_series_whose_count_reaches_a_gap_day_ends_on_its_last_real_send(tmp_path, language):
    db, session = setup_user(tmp_path, language, "Europe/Berlin")

    _, confirmations = berlin(db, session, language, times=9)

    assert list(confirmations.values()) == [(SERIES_ES, SERIES_EN)[language == "en"].format(GAP[language].format(("lunes 29 de marzo", "Monday, March 29")[language == "en"]))]


def minute_series(tmp_path, language="en"):
    db, session = setup_user(tmp_path, language)
    return db, add_scheduled_task(
        db, session.user_id, PILL[language], "discord", "key-1", "2026-12-16", "10:00", "2026-12-16 15:00:00",
        max_active=50, days=EVERY, every_minutes=1, window_start="10:00", window_end="10:30",
    )[0]


def claim_and_record(db, claim_at, record_at, claimed=None):
    """Claim the series at one time and record that claim at another, or record an earlier claim."""
    [task] = claimed or schedule.claim_due(db, "discord", utc(claim_at))
    schedule.record_delivery(db, {}, task, schedule.reminder_text(task, utc(record_at)), utc(record_at))
    return task


@pytest.mark.parametrize("language", ["es", "en"])
def test_guard_a_late_record_moves_a_one_minute_series_once_and_its_next_time_is_not_late(tmp_path, language):
    db, task_id = minute_series(tmp_path, language)

    claim_and_record(db, "2026-12-16 15:00:00", "2026-12-16 15:01:20")
    assert [row_of(db, task_id)[key] for key in ("local_time", "occurrences")] == ["10:01", 1]
    [task] = schedule.claim_due(db, "discord", utc("2026-12-16 15:01:30"))
    assert task["local_time"] == "10:01"
    assert schedule.reminder_text(task, utc("2026-12-16 15:01:30")) == msg("task_reminder", language, text=PILL[language])
    claim_and_record(db, "", "2026-12-16 15:01:30", [task])

    assert [row_of(db, task_id)[key] for key in ("local_time", "occurrences")] == ["10:02", 2]


@pytest.mark.parametrize("first, refused", [("BA", 1), ("AB", 0)])
def test_a_record_after_the_claim_went_stale_and_was_claimed_again_never_moves_the_series_back(tmp_path, caplog, first, refused):
    db, task_id = minute_series(tmp_path)
    caplog.set_level(logging.INFO)
    [a] = schedule.claim_due(db, "discord", utc("2026-12-16 15:00:00"))
    [b] = schedule.claim_due(db, "discord", utc("2026-12-16 15:05:30"))
    assert (b["local_time"], b["passed"], a["occurrences"], b["occurrences"]) == ("10:05", 5, 0, 0)

    for claimed, when in zip(first, ("15:05:31", "15:05:40")):
        claim_and_record(db, "", f"2026-12-16 {when}", [{"A": a, "B": b}[claimed]])

    assert (row_of(db, task_id)["occurrences"], row_of(db, task_id)["local_time"]) == (6, "10:06")
    assert caplog.text.count("no longer active, left as it was") == refused


def test_a_record_writes_a_series_only_while_its_count_is_below_the_one_it_writes(tmp_path):
    db, task_id = minute_series(tmp_path)
    before = row_of(db, task_id)
    moved = ("2026-12-16", "2026-12-16 15:01:00")

    assert advance_task(db, task_id, 0, *moved, message="sent", local_time="10:01")[0] is False
    assert row_of(db, task_id) == before
    assert advance_task(db, task_id, 6, *moved, message="sent", local_time="10:01")[0] is True
    assert (row_of(db, task_id)["occurrences"], row_of(db, task_id)["state"]) == (6, "active")
    assert advance_task(db, task_id, 2, *moved, message="sent", local_time="10:01")[0] is False
    assert row_of(db, task_id)["occurrences"] == 6
    assert finish_task(db, task_id, "2026-12-16 15:01:20", occurrences=6)[0] is False
    assert row_of(db, task_id)["state"] == "active"
    assert finish_task(db, task_id, "2026-12-16 15:01:20", occurrences=7)[0] is True
    assert (row_of(db, task_id)["state"], row_of(db, task_id)["occurrences"]) == ("done", 7)


OFFER = {"es": "Pídele a Tabris un mensaje motivador", "en": "Ask Tabris for a motivating message"}
NOT_OFFERED = NOT_SCHEDULED + (
    "a reminder that names Tabris is stored only once the user says yes to it. Do not call schedule_task again in this turn: "
    "offer the reminder in your reply, with its text and time, and wait for the user's yes."
)
STORED = "Scheduled task [1] for 2026-12-16 07:00 local time. The code adds the confirmation to your reply."
TOO_LONG = NOT_SCHEDULED + "the text is longer than 500 characters."
PAST = NOT_SCHEDULED + "2026-12-15 07:00 is not after the user's current local time. Ask the user for a time in the future."


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("answered, kind, when, result, stored, made, marked", [
    (False, "offer", "2026-12-16 07:00", NOT_OFFERED, 0, True, False),
    (False, "offer", "mañana", NOT_OFFERED, 0, True, False),
    (False, "long", "2026-12-16 07:00", TOO_LONG, 0, False, False),
    (True, "offer", "2026-12-16 07:00", STORED, 1, False, True),
    (True, "offer", "2026-12-15 07:00", PAST, 0, False, False),
    (False, "close", "2026-12-16 07:00", STORED, 1, False, False),
    (False, "other", "2026-12-16 07:00", STORED, 1, False, False),
])
def test_a_reminder_naming_the_agent_is_stored_only_in_a_turn_that_answers_an_offer(tmp_path, caplog, language, answered, kind, when, result, stored, made, marked):
    caplog.set_level(logging.INFO)
    db, session = setup_user(tmp_path, language)
    session.offer_answered = answered
    text = {"offer": OFFER[language], "long": "Tabris " + "x" * 500, "close": "Tabrisito", "other": PILL[language]}[kind]

    assert schedule.schedule_reminder(db, session, "America/Lima", {}, text, when, now=NOW) == result

    assert [row["text"] for row in rows_of(db)] == ([text] if stored else [])
    assert session.offer_made is made
    assert session.stored_naming_agent is marked
    assert (f"schedule: user {session.user_id} — refused, not_offered" in caplog.text) is (result == NOT_OFFERED)
    assert result != NOT_OFFERED or "mensaje motivador" not in caplog.text and "motivating message" not in caplog.text


@pytest.mark.parametrize("language", ["es", "en"])
def test_one_minute_reads_every_minute_to_the_model_in_the_tools_results_and_in_list_tasks(tmp_path, language):
    db, session = setup_user(tmp_path, language)
    rule = {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 1, "times": 3}
    first, _ = put(db, session, language, utc("2026-12-20 13:00:00"), **rule)
    (row,) = rows_of(db, session.user_id)
    listed = schedule.list_tasks(db, session.user_id, "America/Lima", now=utc("2026-12-20 13:00:00"))
    again, _ = put(db, session, language, utc("2026-12-20 13:00:00"), **rule)
    late, _ = put(db, session, language, utc("2026-12-20 15:00:30"), **rule)
    head, tail = f"task [{row['id']}] repeating every minute from 10:00 to 10:02 on sun, ", "3 times"
    done = " The code adds the confirmation to your reply."

    assert first == f"Scheduled {head}first on 2026-12-20 10:00 local time, {tail}.{done}"
    assert again == f"Already scheduled as {head}next on 2026-12-20 10:00 local time, {tail}; nothing new was stored.{done}"
    assert late == f"Already scheduled as {head}2026-12-20 10:00 local time is sent now, then next on 2026-12-20 10:01 local time, {tail}; nothing new was stored.{done}"
    assert f"[{row['id']}] {PILL[language]} — next: 2026-12-20 10:00 Sunday; every minute 10:00–10:02 on sun, 3 times in all, 0 already sent" in listed
    assert not any("every 1 min" in text for text in (first, again, late, listed))


@pytest.mark.parametrize("until, expected_last, checked", [(date(2027, 6, 30), date(2027, 6, 30), 0), (date(2027, 3, 28), date(2027, 3, 28), 1)])
def test_last_for_until_checks_no_grid_time_on_a_day_whose_clock_does_not_change_and_checks_one_that_does(monkeypatch, until, expected_last, checked):
    calls = []
    real = schedule._occurrence_if_exists
    monkeypatch.setattr(schedule, "_occurrence_if_exists", lambda *args: calls.append(args) or real(*args))

    last = schedule._last_for_until(date(2027, 1, 4), until, "09:00", EVERY, "Europe/Berlin", (1, "09:00", "09:59"))

    assert (last, len(calls)) == (expected_last, checked)


@given(st.integers(1, 15), CLOCK, st.sampled_from(ZONES), st.dates(date(2001, 1, 1), date(2098, 12, 31)), st.data(), st.integers(0, 3600))
def test_guard_catch_up_rule_sends_the_latest_grid_time_and_is_never_late_for_short_intervals(every, start, zone_name, day, data, delay):
    grid = schedule.grid_times(every, start, "23:59")
    clock = data.draw(st.sampled_from(grid))
    assume(exists(day, clock, zone_name))
    due, window = schedule.occurrence_due(day, clock, zone_name), (every, start, "23:59")
    task = {"local_date": day.isoformat(), "local_time": clock, "due_at": schedule._stamp(due), "days": EVERY, "every_minutes": every,
            "window_start": start, "window_end": "23:59", "timezone": zone_name, "occurrences": 0, "times": None, "until_date": None,
            "text": PILL["en"], "language": "en"}
    now = due + timedelta(seconds=delay)
    caught = schedule._catch_up(task, now)
    _, following = schedule.next_occurrence(date.fromisoformat(caught["local_date"]), caught["local_time"], EVERY, zone_name, window)
    assert utc(caught["due_at"]) <= now and caught["local_time"] in grid and caught["passed"] >= 0 and following > now
    if zone_name in ("UTC", "America/Lima") and now.astimezone(ZoneInfo(zone_name)).date() == day and every <= 5:
        assert schedule.reminder_text(caught, now) == msg("task_reminder", "en", text=PILL["en"])


@pytest.mark.parametrize("every, window_end, times, stored_end, sends", [(5, "12:00", None, "12:00", 37), (1, "09:59", None, "09:59", 60), (1, None, 60, "09:59", 60)])
def test_a_series_of_at_most_60_sends_a_day_is_stored(tmp_path, every, window_end, times, stored_end, sends):
    db, session = setup_user(tmp_path)

    ask(db, session, "en", utc("2026-12-16 13:00:00"), every_minutes=every, window_end=window_end, times=times, for_days=None if times else 14)

    (row,) = rows_of(db, session.user_id)
    assert (row["state"], row["every_minutes"], row["window_start"], row["window_end"]) == ("active", every, "09:00", stored_end)
    assert len(schedule.grid_times(every, "09:00", stored_end)) == sends


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_run_given_by_its_count_across_the_spring_gap_sends_the_rest_the_next_day(tmp_path, language):
    db, session = setup_user(tmp_path, language, "Europe/Berlin")

    _, confirmations = put(db, session, language, utc("2027-03-27 12:00:00"), "Europe/Berlin", when="2027-03-28 01:30", days=ALL, every_minutes=30, times=4)

    (row,) = rows_of(db, session.user_id)
    assert (row["window_start"], row["window_end"]) == ("01:30", "03:00")
    tail = ("todos los días, cada 30 minutos de 01:30 a 03:00, del domingo 28 al lunes 29 de marzo.", "every day, every 30 minutes from 01:30 to 03:00, from Sunday, March 28 to Monday, March 29.")
    assert confirmations == {row["id"]: (SERIES_ES, SERIES_EN)[language == "en"].format(tail[language == "en"])}
    assert drive(db, row["id"]) == [("2027-03-28", "01:30"), ("2027-03-28", "03:00"), ("2027-03-29", "01:30"), ("2027-03-29", "02:00")]
    assert (row_of(db, row["id"])["state"], row_of(db, row["id"])["occurrences"]) == ("done", 4)


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_run_given_by_its_count_asked_again_stores_nothing(tmp_path, language):
    db, session = setup_user(tmp_path, language)
    ask_run = lambda: put(db, session, language, utc("2026-12-20 13:00:00"), when="2026-12-20 10:00", days=["sun"], every_minutes=5, times=6)
    _, shown = ask_run()

    again, same = ask_run()

    assert again.startswith("Already scheduled as task [") and same == shown and len(rows_of(db)) == 1


@given(CLOCK, st.integers(1, 1440), st.integers(2, 2000))
@example("08:00", 959, 2)
@example("08:00", 960, 2)
def test_run_end_rule_is_the_last_of_times_grid_times_or_none_past_the_day(start, every, times):
    end = schedule.run_end(start, every, times)
    if minutes(start) + every * (times - 1) >= 1440:
        assert end is None
    else:
        grid = schedule.grid_times(every, start, end)
        assert (len(grid), grid[0], grid[-1]) == (times, start, end)


def test_a_kept_send_is_left_unclaimed_while_other_due_tasks_are_claimed(tmp_path):
    db, task_id = minute_series(tmp_path)
    user_id = row_of(db, task_id)["user_id"]
    other_id = add_scheduled_task(
        db, user_id, OTHER_TEXTS["en"], "discord", "key-1", "2026-12-16", "10:05", "2026-12-16 15:05:00", max_active=50
    )[0]
    [task] = schedule.claim_due(db, "discord", utc("2026-12-16 15:00:00"))
    schedule.keep_unrecorded(task, "sent", utc("2026-12-16 15:00:00"), sqlite3.OperationalError("database is locked"))

    claimed = schedule.claim_due(db, "discord", utc("2026-12-16 15:05:30"))

    row = row_of(db, task_id)
    assert [t["id"] for t in claimed] == [other_id]
    assert (row["claimed_at"], row["occurrences"], row["local_time"]) == ("2026-12-16 15:00:00", 0, "10:00")


@pytest.mark.parametrize("excluded, expected", [
    ((), "ab"), (("a",), "b"), (("b", "a"), ""), ((999,), "ab"), (("c",), "ab"),
])
def test_a_claim_never_takes_an_excluded_task(tmp_path, excluded, expected):
    db, session = setup_user(tmp_path)
    ids = {
        name: add_scheduled_task(db, session.user_id, text, channel, "key-1", "2026-12-16", "10:00", due, max_active=50)[0]
        for name, text, channel, due in (
            ("a", PILL["en"], "discord", "2026-12-16 15:00:00"),
            ("b", OTHER_TEXTS["en"], "discord", "2026-12-16 15:01:00"),
            ("c", OTHER_TEXTS["es"], "cli", "2026-12-16 15:00:00"),
        )
    }

    result = claim_due_tasks(
        db, "discord", "2026-12-16 15:02:00", "2026-12-16 14:57:00", excluded=tuple(ids.get(name, name) for name in excluded)
    )

    assert [t["id"] for t in result] == [ids[name] for name in expected]
    for name in "ab":
        assert row_of(db, ids[name])["claimed_at"] == ("2026-12-16 15:02:00" if name in expected else None)
