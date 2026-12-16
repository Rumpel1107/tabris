from datetime import date, timedelta

import pytest
from hypothesis import assume, example, given, strategies as st
from zoneinfo import ZoneInfo

import core.schedule as schedule
from core.strings import msg
from tests.test_schedule import ALL, CLOCK, DAYS, EVERY, OTHER_TEXTS, PILL, SERIES_EN, SERIES_ES, WEEK, ZONES, row_of, rows_of, setup_user, utc

PREFIX = {"es": "de lunes a viernes, cada 45 minutos de 09:00 a 19:30, ", "en": "Monday to Friday, every 45 minutes from 09:00 to 19:30, "}
ASK = {"days": WEEK, "every_minutes": 45, "window_end": "20:00", "for_days": 14}


def minutes(clock):
    return int(clock[:2]) * 60 + int(clock[3:])


def exists(day, clock, zone_name):
    return schedule.occurrence_due(day, clock, zone_name).astimezone(ZoneInfo(zone_name)).strftime("%Y-%m-%d %H:%M") == f"{day} {clock}"


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), st.integers(15, 240), st.integers(0, 1380), st.integers(1, 6), DAYS, st.sampled_from(ZONES))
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


@given(st.integers(15, 240), CLOCK, CLOCK)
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
    assert later.startswith(start) and "next on 2026-12-16 11:15 local time, until 2026-12-29; nothing new was stored. " in later and len(rows_of(db)) == 1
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
])
def test_an_interval_task_with_times_sends_that_many_grid_times_then_ends(tmp_path, language, now, rule, sends, tail_es, tail_en, result_tail):
    db, session = setup_user(tmp_path, language)

    result, confirmations = ask(db, session, language, utc(now), **rule)

    (row,) = rows_of(db, session.user_id)
    assert result_tail is None or result == f"Scheduled task [{row['id']}] {result_tail}"
    assert confirmations == {row["id"]: (SERIES_ES.format(tail_es), SERIES_EN.format(tail_en))[language == "en"]}
    assert drive(db, row["id"]) == sends
    assert (row_of(db, row["id"])["state"], row_of(db, row["id"])["occurrences"]) == ("done", 5)


@given(st.dates(date(2001, 1, 1), date(2098, 12, 31)), st.integers(15, 240), st.integers(0, 1380), st.integers(1, 6), DAYS, st.sampled_from(ZONES), st.integers(1, 200))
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
