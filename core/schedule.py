import logging
import re
from datetime import date, datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from core.db import add_scheduled_task, advance_task, cancel_scheduled_task, claim_due_tasks, count_task_refusal, finish_task, get_active_tasks, get_user, set_task_dues
from core.session import NOT_OFFERED, note_stored, refuse_unoffered
from core.strings import MONTHS, WEEKDAYS, WEEKDAYS_PLURAL, msg

logger = logging.getLogger(__name__)

MAX_ACTIVE_TASKS = 50  # maximum active tasks per user
MAX_TASK_CHARS = 500  # maximum reminder text length
NOT_SCHEDULED = "Nothing was scheduled: "
NOT_CANCELLED = "No active task with id "
ALREADY_SCHEDULED = "Already scheduled as task "
CLAIM_STALE_MINUTES = 5
MAX_SEND_ATTEMPTS = 10
LATE_AFTER_MINUTES = 5
DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MIN_INTERVAL_MINUTES = 1
MAX_SENDS_A_DAY = 60
_unrecorded: dict[int, tuple[dict, str, datetime]] = {}

SCHEDULE_TASK_TOOL = {
    "type": "function",
    "function": {
        "name": "schedule_task",
        "description": (
            "Schedule ONE reminder that is sent to the user once, repeated on chosen weekdays at the same local time, "
            "or repeated every N minutes inside a daily time window. Use it ONLY when the user asks to be reminded "
            "of something. `when` is the user's local time, in the same zone as the time stamp at the start of each "
            "user message, written YYYY-MM-DD HH:MM with no offset: work it out from that stamp. For a repeated "
            "reminder, `when` is its first time; for one every N minutes, `when` is the first day at the window's "
            "start, even if that hour has already passed today. A request like \"every 45 minutes from 9 to 20\" or "
            "\"cada 45 minutos de 9 a 20\" is ONE call with every_minutes and window_end, never one call per time. "
            "A request with a count and no end hour, like \"every 3 minutes, 4 times, from 9:00\" or "
            "\"cada 3 minutos, 4 veces, desde las 9:00\", is ONE call with every_minutes and times and no "
            "window_end: never work out an end hour yourself. For a run inside one day, days is that day alone. "
            "For \"during N days\" or \"for N weeks\" give for_days (2 weeks = 14) and never work out an end "
            "date yourself; use until only for a date the user names."
            " This tool only sends the fixed text given now: it cannot write, look up or summarize anything "
            "when the time comes. When the user asks for something to be written or looked up at a time, "
            "like \"every Friday at 18:00 write me a poem\" or \"cada mañana a las 9 hazme un resumen del clima\", "
            "do not call it: say you cannot yet write a message at a set hour, and offer a fixed reminder "
            "that asks you for one, like \"Ask Tabris for a poem\" or \"Pídele a Tabris un poema\". "
            "A reminder of something the user will do, like \"remind me to call Ana at 7\" or "
            "\"recuérdame llamar a Ana a las 7\", is still a call."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "What to remind the user of, in the user's own words and language"},
                "when": {"type": "string", "description": "The user's local date and time, YYYY-MM-DD HH:MM, after now; for an every-N-minutes reminder, the window's start on its first day"},
                "days": {"type": "array", "items": {"type": "string", "enum": list(DAY_NAMES)}, "description": "Weekdays it repeats on; all seven for every day. Leave it out for a reminder sent once. Required with every_minutes."},
                "every_minutes": {"type": "integer", "description": "Repeat every this many minutes (1 or more) inside the daily window, from when's time. Only with days, and with window_end or times."},
                "window_end": {"type": "string", "description": "The local time the daily window ends, HH:MM, as the user said it. Only with every_minutes; leave it out when the user gives a count of sends and no end hour."},
                "for_days": {"type": "integer", "description": "How many days the reminder lasts, counted from its first day, when the user says during N days or for N weeks. Only with days, never with until or times."},
                "until": {"type": "string", "description": "The last local date it may be sent, YYYY-MM-DD, inclusive, only when the user names that date. Only with days, never with times or for_days."},
                "times": {"type": "integer", "description": "How many times it is sent in all, across all its days, only when the user gives a count of sends. Only with days, never with until or for_days."},
            },
            "required": ["text", "when"],
        },
    },
}

LIST_TASKS_TOOL = {
    "type": "function",
    "function": {
        "name": "list_tasks",
        "description": "List the user's active scheduled tasks (reminders), each with its id, its next time in the user's local time and how it repeats. Use it when the user asks what reminders or tasks they have, and before cancelling one. It takes no arguments.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}

CANCEL_TASK_TOOL = {
    "type": "function",
    "function": {
        "name": "cancel_task",
        "description": "Cancel one of the user's active scheduled tasks, by the id list_tasks shows. Use it ONLY when the user asks to cancel or delete a reminder. If list_tasks has not run in this turn, call it first to find the id; if more than one task could be meant, ask the user which.",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "The id of the task, as list_tasks shows it"},
            },
            "required": ["task_id"],
        },
    },
}


def _recurrence(task: dict) -> str:
    """Format a task's recurrence and any finite end for the model."""
    if task.get("every_minutes") is not None:
        days = task["days"].split(",")
        indexes = [DAY_NAMES.index(day) for day in days]
        shown_days = f"{days[0]}–{days[-1]}" if len(days) >= 3 and indexes == list(range(indexes[0], indexes[-1] + 1)) else task["days"]
        recurrence = f"{_every_for_model(task['every_minutes'], 'min')} {task['window_start']}–{task['window_end']} on {shown_days}"
    else:
        recurrence = "once" if task["days"] is None else _recurrence_text(task["days"], "en")
    if task["until_date"] is not None:
        recurrence += f", until {task['until_date']} inclusive"
    if task["times"] is not None:
        recurrence += f", {task['times']} times in all, {task['occurrences']} already sent"
    return recurrence


def _one_line(text: str) -> str:
    return " ".join(text.split())


def list_tasks(db_path: str, user_id: int, timezone: str, now: datetime | None = None) -> str:
    """Return this user's active tasks with their next local time and recurrence."""
    now = now or datetime.now(dt_timezone.utc)
    tasks = get_active_tasks(db_path, user_id)
    count = len(tasks)
    logger.info(f"schedule: user {user_id} — listed {count} active task(s)")
    if not tasks:
        return "The user has no active tasks."
    lines = [f"Active tasks: {count} of {MAX_ACTIVE_TASKS}. Times are the user's local time ({timezone})."]
    zone = ZoneInfo(timezone)
    for task in tasks:
        due_at = datetime.strptime(task["due_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt_timezone.utc)
        moment = due_at.astimezone(zone)
        when = "overdue since" if due_at <= now else "next:"
        text = _one_line(task["text"])
        lines.append(
            f"[{task['id']}] {text} — {when} {moment:%Y-%m-%d %H:%M} "
            f"{WEEKDAYS['en'][moment.weekday()]}"
            f"{', awaiting delivery' if due_at <= now else ''}; {_recurrence(task)}"
        )
    return "\n".join(lines)


def cancel_task(db_path: str, user_id: int, task_id: int, now: datetime | None = None) -> str:
    """Cancel this user's active task and return a text-only result for the model."""
    stamp = _stamp(now or datetime.now(dt_timezone.utc))
    cancelled = 1 <= task_id <= 2**63 - 1 and cancel_scheduled_task(db_path, user_id, task_id, stamp)
    if cancelled:
        logger.info(f"schedule: user {user_id} — task {task_id} cancelled")
        return f"Cancelled task [{task_id}]. It will not be sent."
    logger.info(f"schedule: user {user_id} — cancel refused, no active task {task_id}")
    return f"{NOT_CANCELLED}{task_id}."


def occurrence_due(day: date, local_time: str, timezone: str) -> datetime:
    """Return a local calendar occurrence as a UTC instant."""
    local = datetime.strptime(f"{day.isoformat()} {local_time}", "%Y-%m-%d %H:%M")
    return local.replace(tzinfo=ZoneInfo(timezone), fold=0).astimezone(dt_timezone.utc)


def grid_times(every_minutes: int, window_start: str, window_end: str) -> list[str]:
    """Return the local clock times on an interval's daily grid."""
    start = int(window_start[:2]) * 60 + int(window_start[3:])
    end = int(window_end[:2]) * 60 + int(window_end[3:])
    return [f"{minute // 60:02d}:{minute % 60:02d}" for minute in range(start, end + 1, every_minutes)]


def run_end(window_start: str, every_minutes: int, times: int) -> str | None:
    """Return the HH:MM of a run's last send, or None when it would pass 23:59."""
    minute = int(window_start[:2]) * 60 + int(window_start[3:]) + every_minutes * (times - 1)
    return None if minute >= 1440 else f"{minute // 60:02d}:{minute % 60:02d}"


def _occurrence_if_exists(day: date, local_time: str, timezone: str) -> datetime | None:
    due = occurrence_due(day, local_time, timezone)
    local = due.astimezone(ZoneInfo(timezone))
    return due if local.date() == day and local.strftime("%H:%M") == local_time else None


def _find_occurrence(
    start: date, local_time: str, days: str, timezone: str,
    window: tuple[int, str, str] | None = None,
) -> tuple[date, datetime]:
    chosen = set(days.split(","))
    zone = ZoneInfo(timezone)
    clocks = grid_times(*window) if window is not None else []
    current = start
    while True:
        if DAY_NAMES[current.weekday()] in chosen:
            if window is None:
                due = occurrence_due(current, local_time, timezone)
                if due.astimezone(zone).date() == current:
                    return current, due
            else:
                threshold = local_time if current == start else window[1]
                for clock in clocks:
                    if clock < threshold:
                        continue
                    due = _occurrence_if_exists(current, clock, timezone)
                    if due is not None:
                        return current, due
        current += timedelta(days=1)


def next_occurrence(
    day: date, local_time: str, days: str, timezone: str,
    window: tuple[int, str, str] | None = None,
) -> tuple[date, datetime]:
    """Find the next chosen local date and its UTC instant."""
    if window:
        later = next((t for t in grid_times(*window) if t > local_time), None)
        if later is not None:
            return _find_occurrence(day, later, days, timezone, window)
        return _find_occurrence(day + timedelta(days=1), window[1], days, timezone, window)
    return _find_occurrence(day + timedelta(days=1), local_time, days, timezone)


def parse_when(when: str, timezone: str, now: datetime, today_allowed: bool = False) -> datetime:
    """Parse a local minute and return its UTC instant."""
    value = when.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", value):
        raise ValueError("unreadable")
    try:
        local = datetime.strptime(value, "%Y-%m-%d %H:%M")
        due_at = occurrence_due(local.date(), local.strftime("%H:%M"), timezone)
    except ValueError as error:
        raise ValueError("unreadable") from error
    if due_at <= now and not (today_allowed and local.date() == now.astimezone(ZoneInfo(timezone)).date()):
        raise ValueError("past")
    return due_at


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def reschedule_for_zone(db_path: str, user_id: int, timezone: str, now: datetime | None = None) -> int:
    """Recompute every active task's UTC due time from its stored local date and time."""
    now = now or datetime.now(dt_timezone.utc)
    tasks = get_active_tasks(db_path, user_id)
    dues = []
    for task in tasks:
        local_date, local_time = task["local_date"], task["local_time"]
        if task.get("every_minutes") is not None:
            window = (task["every_minutes"], task["window_start"], task["window_end"])
            day, due = _find_occurrence(date.fromisoformat(local_date), local_time, task["days"], timezone, window)
            if task["until_date"] and day > date.fromisoformat(task["until_date"]):
                finish_task(db_path, task["id"], _stamp(now))
                continue
            local_date, local_time = day.isoformat(), due.astimezone(ZoneInfo(timezone)).strftime("%H:%M")
        else:
            due = occurrence_due(date.fromisoformat(local_date), local_time, timezone)
        dues.append((task["id"], _stamp(due), local_date, local_time))
    set_task_dues(db_path, user_id, dues)
    logger.info(f"schedule: user {user_id} — {len(tasks)} active task(s) recomputed for the new zone")
    return len(tasks)


def format_day(day: date, language: str, with_month: bool = True) -> str:
    """Format a day using Tabris's localized weekday and month names."""
    weekday, month = WEEKDAYS[language][day.weekday()], MONTHS[language][day.month - 1]
    if language == "es":
        return f"{weekday} {day.day}" + (f" de {month}" if with_month else "")
    return f"{weekday}, {month} {day.day}"


def _refuse(user_id: int, kind: str, reason: str) -> str:
    logger.info(f"schedule: user {user_id} — refused, {kind}")
    return NOT_SCHEDULED + reason


def _last_for_until(
    first: date, until: date, local_time: str, days: str, timezone: str,
    window: tuple[int, str, str] | None = None,
) -> date:
    """Return the last chosen day with a real send on or before the end."""
    chosen = set(days.split(","))
    zone = ZoneInfo(timezone)
    clocks = grid_times(*window) if window is not None else []
    current = until
    while current > first:
        if DAY_NAMES[current.weekday()] in chosen:
            if window is None:
                due = occurrence_due(current, local_time, timezone)
                exists = due.astimezone(zone).date() == current
            else:
                exists = (
                    _midnight_offset(current, zone) == _midnight_offset(current + timedelta(days=1), zone)
                    or any(_occurrence_if_exists(current, clock, timezone) is not None for clock in clocks)
                )
            if exists:
                return current
        current -= timedelta(days=1)
    return first


def _last_for_times(first: date, days: str, times: int, made: int) -> date:
    """Return the day of the last send still due in the series."""
    offsets = sorted((DAY_NAMES.index(name) - first.weekday()) % 7 for name in days.split(","))
    weeks, remainder = divmod(times - made - 1, len(offsets))
    return first + timedelta(days=7 * weeks + offsets[remainder])


def _last_for_interval_times(
    first: date, local_time: str, days: str, timezone: str,
    window: tuple[int, str, str], times: int,
) -> date:
    grid = grid_times(*window)
    chosen = set(days.split(","))
    weekly = len(grid) * len(chosen)
    remaining = times
    if DAY_NAMES[first.weekday()] in chosen:
        remaining -= sum(_occurrence_if_exists(first, clock, timezone) is not None for clock in grid if clock >= local_time)
    if remaining <= 0:
        return first
    _ = first + timedelta(weeks=remaining // weekly)
    zone = ZoneInfo(timezone)
    day = first + timedelta(days=1)
    while True:
        week = day + timedelta(days=7)
        same_offset = _midnight_offset(day, zone) == _midnight_offset(week, zone)
        if remaining > weekly and same_offset:
            remaining -= weekly
            day = week
            continue
        if DAY_NAMES[day.weekday()] in chosen:
            remaining -= sum(_occurrence_if_exists(day, clock, timezone) is not None for clock in grid)
            if remaining <= 0:
                return day
        day += timedelta(days=1)


def _midnight_offset(day: date, zone: ZoneInfo) -> timedelta | None:
    return datetime.combine(day, datetime.min.time(), zone).utcoffset()


def _recurrence_text(days: str, language: str) -> str:
    indexes = sorted(DAY_NAMES.index(name) for name in days.split(","))
    names = [WEEKDAYS_PLURAL[language][index] for index in indexes]
    if len(indexes) == 7:
        return msg("task_every_day", language)
    if 3 <= len(indexes) <= 6 and indexes == list(range(indexes[0], indexes[-1] + 1)):
        return msg("task_range", language, first=WEEKDAYS[language][indexes[0]], last=WEEKDAYS[language][indexes[-1]])
    joined = f" {msg('task_and', language)} ".join(names) if len(names) == 2 else (
        f", ".join(names[:-1]) + f" {msg('task_and', language)} {names[-1]}"
    ) if len(names) > 2 else names[0]
    return msg("task_on_days", language, days=joined)


def _span(first: date, last: date | None, language: str) -> str:
    if last is None:
        return msg("task_starting", language, first=format_day(first, language))
    same_month = first.year == last.year and first.month == last.month
    return msg(
        "task_from_to", language,
        first=format_day(first, language, not (language == "es" and same_month)), last=format_day(last, language),
    )


def _confirmation(
    task: dict, language: str, timezone: str, count: int, interval_last: date | None = None,
) -> str:
    first = date.fromisoformat(task["local_date"])
    days = task["days"]
    if task.get("every_minutes") is not None:
        if interval_last is not None:
            last = interval_last
        elif task["until_date"]:
            last = _last_for_until(
                first, date.fromisoformat(task["until_date"]), task["window_start"], days, timezone,
                (task["every_minutes"], task["window_start"], task["window_end"]),
            )
        elif task["times"] is not None:
            last = _last_for_interval_times(
                first, task["local_time"], days, timezone,
                (task["every_minutes"], task["window_start"], task["window_end"]),
                task["times"] - task.get("occurrences", 0) - task.get("passed", 0),
            )
        else:
            last = None
        common = {
            "text": task["text"], "interval": _interval_text(task["every_minutes"], language),
            "start": task["window_start"], "end": task["window_end"], "count": count, "limit": MAX_ACTIVE_TASKS,
        }
        if last == first:
            return msg("task_interval_once_confirmation", language, **common, date=format_day(first, language))
        return msg(
            "task_interval_confirmation", language, **common,
            recurrence=_recurrence_text(days, language), span=_span(first, last, language),
        )
    last = (
        _last_for_until(first, date.fromisoformat(task["until_date"]), task["local_time"], days, timezone)
        if task["until_date"] else
        _last_for_times(first, days, task["times"], task.get("occurrences", 0) + task.get("passed", 0))
        if task["times"] is not None else None
    ) if days is not None else None
    if days is None or last == first:
        return msg(
            "task_once_confirmation", language, text=task["text"], date=format_day(first, language),
            time=task["local_time"], count=count, limit=MAX_ACTIVE_TASKS,
        )
    span = _span(first, last, language)
    return msg(
        "task_recurring_confirmation", language, text=task["text"],
        recurrence=_recurrence_text(days, language), time=task["local_time"], span=span,
        count=count, limit=MAX_ACTIVE_TASKS,
    )


def _interval_text(minutes: int, language: str) -> str:
    if minutes == 1:
        return msg("task_every_minute", language)
    if minutes == 60:
        return msg("task_every_hour", language)
    if minutes > 60 and minutes % 60 == 0:
        return msg("task_every_hours", language, hours=minutes // 60)
    return msg("task_every_minutes", language, minutes=minutes)


def _every_for_model(minutes: int, unit: str = "minutes") -> str:
    return msg("task_every_minute", "en") if minutes == 1 else f"every {minutes} {unit}"


def recount_confirmations(
    db_path: str, user_id: int, language: str, timezone: str, confirmations: dict[int, str],
    now: datetime | None = None,
) -> None:
    """Refresh confirmations against the user's active tasks at the end of a turn."""
    now = now or datetime.now(dt_timezone.utc)
    active = get_active_tasks(db_path, user_id)
    active_by_id = {task["id"]: task for task in active}
    for task_id in list(confirmations):
        task = active_by_id.get(task_id)
        if task is None:
            del confirmations[task_id]
        else:
            if task.get("days"):
                task = _catch_up({**task, "timezone": timezone}, now)
            confirmations[task_id] = _confirmation(task, language, timezone, len(active))


def schedule_reminder(
    db_path: str, session, timezone: str, confirmations: dict[int, str], text: str, when: str,
    days: list[str] | None = None, until: str | None = None, times: int | None = None,
    every_minutes: int | None = None, window_end: str | None = None, for_days: int | None = None,
    now: datetime | None = None,
) -> str:
    """Store a validated reminder and prepare its code-written confirmation."""
    text = text.strip()
    if not any(char.isprintable() and not char.isspace() for char in text):
        return _refuse(session.user_id, "empty", "the text is empty.")
    if len(text) > MAX_TASK_CHARS:
        return _refuse(session.user_id, "too_long", f"the text is longer than {MAX_TASK_CHARS} characters.")
    if refuse_unoffered(session, text):
        return _refuse(session.user_id, "not_offered", NOT_OFFERED)
    if (window_end is not None and every_minutes is None) or (
        every_minutes is not None and window_end is None and times is None
    ):
        return _refuse(
            session.user_id, "interval_incomplete",
            "`window_end` goes only with `every_minutes`, and `every_minutes` needs `window_end` or `times`.",
        )
    if every_minutes is not None and (isinstance(every_minutes, bool) or not isinstance(every_minutes, int) or every_minutes < MIN_INTERVAL_MINUTES):
        return _refuse(
            session.user_id, "interval_too_short",
            f"`every_minutes` must be a whole number of minutes, {MIN_INTERVAL_MINUTES} or more.",
        )
    interval = every_minutes is not None
    now = now if now is not None else datetime.now(dt_timezone.utc)
    try:
        due_at = parse_when(when, timezone, now, today_allowed=interval)
    except ValueError as error:
        kind = str(error)
        reason = (
            "`when` must be the user's local time written YYYY-MM-DD HH:MM. Ask the user for the date and time."
            if kind == "unreadable" else
            f"{when} is on a date before the user's current local date. Ask the user for today or a later day."
            if interval else
            f"{when} is not after the user's current local time. Ask the user for a time in the future."
        )
        return _refuse(session.user_id, kind, reason)
    if days == []:
        return _refuse(session.user_id, "days_empty", "`days` is empty: leave it out for a reminder sent once.")
    if days is not None and any(not isinstance(item, str) or item not in DAY_NAMES for item in days):
        return _refuse(session.user_id, "unknown_day", "`days` may hold only mon, tue, wed, thu, fri, sat, sun.")
    if times is not None and (isinstance(times, bool) or not isinstance(times, int) or times < 1):
        return _refuse(session.user_id, "times_below_one", "`times` must be 1 or more.")
    if for_days is not None and days is None:
        return _refuse(session.user_id, "for_days_without_days", "`for_days` needs `days`; a reminder sent once has no end.")
    if for_days is not None and (until is not None or times is not None):
        return _refuse(session.user_id, "for_days_and_end", "give `for_days`, `until` or `times`, only one.")
    if for_days is not None and (isinstance(for_days, bool) or not isinstance(for_days, int) or for_days < 1):
        return _refuse(session.user_id, "for_days_below_one", "`for_days` must be 1 or more.")
    if interval and days is None:
        return _refuse(session.user_id, "interval_without_days", "`every_minutes` needs `days`; all seven for every day.")
    if (until is not None or times is not None) and days is None:
        return _refuse(session.user_id, "end_without_days", "`until` and `times` need `days`; a reminder sent once has no end.")
    if until is not None and times is not None:
        return _refuse(session.user_id, "until_and_times", "give `until` or `times`, not both.")
    until_day = None
    if until is not None:
        try:
            if not isinstance(until, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
                raise ValueError
            until_day = date.fromisoformat(until)
        except ValueError:
            return _refuse(session.user_id, "until_unreadable", "`until` must be a local date written YYYY-MM-DD.")
    window_start = when.strip()[11:] if interval else None
    stored_end = None
    if interval:
        if window_end is None:
            if times == 1:
                return _refuse(
                    session.user_id, "window_too_short",
                    "`every_minutes` with `times` 1 is a single send: schedule a plain reminder, with no `every_minutes` and no `days`.",
                )
            window_end = run_end(window_start, every_minutes, times)
            if window_end is None:
                return _refuse(
                    session.user_id, "run_past_midnight",
                    f"`every_minutes` {every_minutes}, `times` {times} from {window_start} would end past 23:59 on the clock; a window ends on the day it starts. Ask the user for fewer times or a shorter interval.",
                )
        try:
            if not isinstance(window_end, str) or not re.fullmatch(r"\d{2}:\d{2}", window_end):
                raise ValueError
            datetime.strptime(window_end, "%H:%M")
        except ValueError:
            return _refuse(session.user_id, "window_end_unreadable", "`window_end` must be a local time written HH:MM.")
        if window_end <= window_start:
            return _refuse(
                session.user_id, "window_end_not_after_start",
                f"`window_end` {window_end} is not after the window's start, {window_start}; a window ends on the day it starts.",
            )
        grid = grid_times(every_minutes, window_start, window_end)
        if len(grid) < 2:
            return _refuse(
                session.user_id, "window_too_short",
                f"every {every_minutes} minutes from {window_start} to {window_end} fits only one time. Ask the user for a longer window or a shorter interval.",
            )
        if len(grid) > MAX_SENDS_A_DAY:
            return _refuse(
                session.user_id, "too_many_a_day",
                f"`every_minutes` {every_minutes} from {window_start} to {window_end} sends {len(grid)} times a day; a series sends at most {MAX_SENDS_A_DAY} times a day. Ask the user for a longer interval, a shorter window or fewer times.",
            )
    local = due_at.astimezone(ZoneInfo(timezone))
    if days is None:
        local_date, local_time = local.strftime("%Y-%m-%d"), local.strftime("%H:%M")
        first, first_due = local.date(), due_at
        stored_days = None
    else:
        local_time = when.strip()[11:]
        chosen = set(days)
        stored_days = ",".join(name for name in DAY_NAMES if name in chosen)
        try:
            window = (every_minutes, window_start, window_end) if interval else None
            first, first_due = _find_occurrence(
                local.date(), window_start if interval else local_time, stored_days, timezone, window
            )
            if interval:
                while first_due <= now:
                    local_time = first_due.astimezone(ZoneInfo(timezone)).strftime("%H:%M")
                    first, first_due = next_occurrence(first, local_time, stored_days, timezone, window)
                local_time = first_due.astimezone(ZoneInfo(timezone)).strftime("%H:%M")
                stored_end = grid[-1]
            if for_days is not None:
                until_day = first + timedelta(days=for_days - 1)
                until = until_day.isoformat()
            if until_day is not None and until_day < first:
                return _refuse(
                    session.user_id, "until_before_first",
                    f"`until` {until} is before the first time it would be sent, {first:%Y-%m-%d}. Ask the user for a later end date.",
                )
            last = _last_for_until(first, until_day, local_time, stored_days, timezone, window) if until_day else (
                _last_for_interval_times(first, local_time, stored_days, timezone, window, times)
                if interval and times is not None else
                _last_for_times(first, stored_days, times, 0) if times is not None else None
            )
        except OverflowError:
            return _refuse(session.user_id, "too_far", "the last time it would be sent falls after 9999-12-31.")
        local_date = first.isoformat()
        due_at = first_due
    result = add_scheduled_task(
        db_path, session.user_id, text, session.channel, session.key, local_date, local_time,
        _stamp(due_at), max_active=MAX_ACTIVE_TASKS, days=stored_days, until_date=until, times=times,
        every_minutes=every_minutes, window_start=window_start, window_end=stored_end,
    )
    if result is None:
        return _refuse(session.user_id, "limit", f"the user already has {MAX_ACTIVE_TASKS} active tasks.")
    task_id, active, created = result
    note_stored(session, text)
    confirmation_task = {
        "text": text, "local_date": local_date, "local_time": local_time, "days": stored_days,
        "until_date": until, "times": times, "every_minutes": every_minutes,
        "window_start": window_start, "window_end": stored_end,
    }
    stored_task = next((task for task in get_active_tasks(db_path, session.user_id) if task["id"] == task_id), None) if not created else None
    if stored_task is not None:
        if stored_task.get("days"):
            stored_task = _catch_up({**stored_task, "timezone": timezone}, now)
        confirmation_task = stored_task
    confirmations[task_id] = _confirmation(
        confirmation_task, session.language, timezone, active,
        interval_last=last if interval and (created or stored_task is None) else None,
    )
    if created:
        logger.info(f"schedule: user {session.user_id} — task {task_id} stored, {active} active")
    else:
        logger.info(f"schedule: user {session.user_id} — task {task_id} asked again, nothing stored")
    if interval:
        end = f", until {confirmation_task['until_date']}" if confirmation_task["until_date"] else (
            f", {confirmation_task['times']} times" if confirmation_task["times"] is not None else ""
        )
        prefix = f"Scheduled task [{task_id}]" if created else f"{ALREADY_SCHEDULED}[{task_id}]"
        if not created and stored_task is not None and datetime.strptime(confirmation_task["due_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt_timezone.utc) <= now:
            due = datetime.strptime(confirmation_task["due_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt_timezone.utc)
            after_day, after_due = next_occurrence(
                date.fromisoformat(confirmation_task["local_date"]), confirmation_task["local_time"],
                confirmation_task["days"], timezone,
                (confirmation_task["every_minutes"], confirmation_task["window_start"], confirmation_task["window_end"]),
            )
            after_time = after_due.astimezone(ZoneInfo(timezone)).strftime("%H:%M")
            last = (
                confirmation_task["times"] is not None
                and confirmation_task.get("occurrences", 0) + confirmation_task.get("passed", 0) + 1 >= confirmation_task["times"]
            ) or bool(confirmation_task["until_date"] and after_day > date.fromisoformat(confirmation_task["until_date"]))
            late = ", late" if now - due > timedelta(minutes=LATE_AFTER_MINUTES) else ""
            end_rule = f", until {confirmation_task['until_date']}" if confirmation_task["until_date"] else (
                f", {confirmation_task['times']} times" if confirmation_task["times"] is not None else ""
            )
            sent = f"{confirmation_task['local_date']} {confirmation_task['local_time']} local time is sent now{late}"
            following = f", then next on {after_day} {after_time} local time"
            ending = f", the last send{end_rule}" if last else f"{following}{end_rule}"
            return (
                f"{prefix} repeating {_every_for_model(confirmation_task['every_minutes'])} from "
                f"{confirmation_task['window_start']} to {confirmation_task['window_end']} on {confirmation_task['days']}, "
                f"{sent}{ending}; nothing new was stored. The code adds the confirmation to your reply."
            )
        action = "first" if created else "next"
        extra = "" if created else "; nothing new was stored"
        return (
            f"{prefix} repeating {_every_for_model(confirmation_task['every_minutes'])} from "
            f"{confirmation_task['window_start']} to {confirmation_task['window_end']} on {confirmation_task['days']}, "
            f"{action} on {confirmation_task['local_date']} {confirmation_task['local_time']} local time{end}{extra}. "
            "The code adds the confirmation to your reply."
        )
    if created:
        if stored_days is not None:
            end = f", until {until}" if until is not None else f", {times} times" if times is not None else ""
            return f"Scheduled task [{task_id}] repeating on {stored_days}, first on {local_date} {local_time} local time{end}. The code adds the confirmation to your reply."
        return f"Scheduled task [{task_id}] for {local_date} {local_time} local time. The code adds the confirmation to your reply."
    if stored_days is not None:
        end = f", until {until}" if until is not None else f", {times} times" if times is not None else ""
        return f"{ALREADY_SCHEDULED}[{task_id}] repeating on {stored_days}, next on {local_date} {local_time} local time{end}; nothing new was stored. The code adds the confirmation to your reply."
    return f"{ALREADY_SCHEDULED}[{task_id}] for {local_date} {local_time} local time; nothing new was stored. The code adds the confirmation to your reply."


def end_with_confirmations(reply: str, confirmations: dict[int, str]) -> str:
    """Append each stored task confirmation after the reply."""
    return "\n\n".join(part for part in (reply, *confirmations.values()) if part)


def claim_due(db_path: str, channel: str, now: datetime, key: str | None = None) -> list[dict]:
    """Claim this channel's due reminders and drop tasks whose destination was unlinked."""
    kept = tuple(_unrecorded.copy())
    tasks = claim_due_tasks(
        db_path, channel, _stamp(now), _stamp(now - timedelta(minutes=CLAIM_STALE_MINUTES)), key, excluded=kept
    )
    owned = []
    for task in tasks:
        if task["owned"]:
            owned.append(_catch_up(task, now) if task.get("days") else task)
            continue
        finish_task(db_path, task["id"], _stamp(now))
        logger.info(
            f"schedule: user {task['user_id']} — task {task['id']} dropped, destination no longer theirs"
        )
    return owned


def _catch_up(task: dict, now: datetime) -> dict:
    current = task.copy()
    day = date.fromisoformat(task["local_date"])
    due = datetime.strptime(task["due_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt_timezone.utc)
    window = (task["every_minutes"], task["window_start"], task["window_end"]) if task.get("every_minutes") else None
    local_time = task["local_time"]
    index, passed = task["occurrences"] + 1, 0
    until = date.fromisoformat(task["until_date"]) if task.get("until_date") else None
    while task.get("times") is None or index + 1 <= task["times"]:
        next_day, next_due = next_occurrence(day, local_time, task["days"], task["timezone"], window)
        if (until is not None and next_day > until) or next_due > now:
            break
        day, due = next_day, next_due
        if window:
            local_time = due.astimezone(ZoneInfo(task["timezone"])).strftime("%H:%M")
        index += 1
        passed += 1
    current.update(local_date=day.isoformat(), local_time=local_time, due_at=_stamp(due), passed=passed)
    return current


def count_refusal(db_path: str, task: dict, now: datetime) -> int | None:
    """Count a permanent refusal and drop the task after the configured limit."""
    return count_task_refusal(db_path, task["id"], MAX_SEND_ATTEMPTS, _stamp(now))


def refusal_status(attempts: int | None) -> str:
    """Format the journal status for a counted refusal."""
    if attempts is None:
        return "released"
    if attempts >= MAX_SEND_ATTEMPTS:
        return f"dropped after {MAX_SEND_ATTEMPTS} refusals"
    return f"refusal {attempts} of {MAX_SEND_ATTEMPTS}, released"


def keep_unrecorded(task: dict, text: str, now: datetime, error: Exception) -> None:
    """Keep a sent reminder for its next record attempt and log the failure."""
    _unrecorded[task["id"]] = (task, text, now)
    logger.warning(
        f"schedule: user {task['user_id']} — task {task['id']} sent, not recorded, "
        f"{type(error).__name__}; claim kept, retried next pass"
    )


def kept_unrecorded(channel: str, key: str | None = None) -> list[tuple[dict, str, datetime]]:
    """Return kept sends for a channel and optional destination key."""
    return [
        entry for entry in _unrecorded.values()
        if entry[0]["channel"] == channel and (key is None or entry[0]["key"] == key)
    ]


def forget_unrecorded(task_id: int) -> None:
    """Remove a kept send after its record succeeds."""
    _unrecorded.pop(task_id, None)


def _late_text(task: dict) -> str:
    weekday = WEEKDAYS[task["language"]][date.fromisoformat(task["local_date"]).weekday()]
    return msg("task_late", task["language"], weekday=weekday, time=task["local_time"], text=task["text"])


def reminder_text(task: dict, now: datetime) -> str:
    """Format the reminder using its stored local date and time when it is late."""
    due_at = datetime.strptime(task["due_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt_timezone.utc)
    if now - due_at > timedelta(minutes=LATE_AFTER_MINUTES):
        return _late_text(task)
    return msg("task_reminder", task["language"], text=task["text"])


def record_delivery(db_path: str, sessions: dict, task: dict, text: str, now: datetime) -> None:
    """Record a sent reminder and add it to its open conversation."""
    recurring = bool(task.get("days"))
    if recurring:
        user = get_user(db_path, task["user_id"])
        timezone = user["timezone"] if user else task["timezone"]
        sent = task["occurrences"] + task.get("passed", 0) + 1
        finished = task.get("times") is not None and sent >= task["times"]
        window = (task["every_minutes"], task["window_start"], task["window_end"]) if task.get("every_minutes") else None
        if not finished:
            next_day, next_due = next_occurrence(
                date.fromisoformat(task["local_date"]), task["local_time"], task["days"], timezone, window
            )
            finished = bool(task.get("until_date") and next_day > date.fromisoformat(task["until_date"]))
        if finished:
            changed, message_id = finish_task(
                db_path, task["id"], _stamp(now), message=text, occurrences=sent,
            )
        else:
            next_time = next_due.astimezone(ZoneInfo(timezone)).strftime("%H:%M") if window else None
            changed, message_id = advance_task(
                db_path, task["id"], sent, next_day.isoformat(), _stamp(next_due), message=text, local_time=next_time,
            )
    else:
        changed, message_id = finish_task(db_path, task["id"], _stamp(now), message=text)
    session = sessions.get((task["channel"], task["key"]))
    if message_id is not None and session and session.user_id == task["user_id"] and session.conversation_history:
        session.conversation_history.append({"role": "assistant", "content": text, "id": message_id})
    late = ", late" if text == _late_text(task) else ""
    logger.info(f"schedule: user {task['user_id']} — task {task['id']} sent{late}")
    if recurring and not changed:
        logger.info(f"schedule: user {task['user_id']} — task {task['id']} no longer active, left as it was")
    elif recurring and finished:
        logger.info(f"schedule: user {task['user_id']} — task {task['id']} finished, {sent} occurrence(s) counted")
    elif recurring:
        logger.info(f"schedule: user {task['user_id']} — task {task['id']} next on {next_day.isoformat()}, {sent} occurrence(s) counted")
    elif not changed:
        logger.info(f"schedule: user {task['user_id']} — task {task['id']} no longer active, left as it was")
