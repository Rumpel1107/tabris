import logging
import re
from datetime import date, datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from core.db import add_scheduled_task, advance_task, cancel_scheduled_task, claim_due_tasks, count_task_refusal, finish_task, get_active_tasks, get_user, set_task_dues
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

SCHEDULE_TASK_TOOL = {
    "type": "function",
    "function": {
        "name": "schedule_task",
        "description": "Schedule a reminder that is sent to the user once, or repeated on chosen weekdays at the same local time. Use it ONLY when the user asks to be reminded of something. `when` is the user's local time, in the same zone as the time stamp at the start of each user message, written YYYY-MM-DD HH:MM with no offset: work it out from that stamp. For a repeated reminder, `when` is its first time.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "What to remind the user of, in the user's own words and language"},
                "when": {"type": "string", "description": "The user's local date and time, YYYY-MM-DD HH:MM, after now"},
                "days": {"type": "array", "items": {"type": "string", "enum": list(DAY_NAMES)}, "description": "Weekdays it repeats on; all seven for every day. Leave it out for a reminder sent once."},
                "until": {"type": "string", "description": "The last local date it may be sent, YYYY-MM-DD, inclusive. Only with days, never with times."},
                "times": {"type": "integer", "description": "How many times it is sent in all. Only with days, never with until."},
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


def _find_occurrence(start: date, local_time: str, days: str, timezone: str) -> tuple[date, datetime]:
    chosen = set(days.split(","))
    zone = ZoneInfo(timezone)
    current = start
    while True:
        if DAY_NAMES[current.weekday()] in chosen:
            due = occurrence_due(current, local_time, timezone)
            if due.astimezone(zone).date() == current:
                return current, due
        current += timedelta(days=1)


def next_occurrence(day: date, local_time: str, days: str, timezone: str) -> tuple[date, datetime]:
    """Find the next chosen local date and its UTC instant."""
    return _find_occurrence(day + timedelta(days=1), local_time, days, timezone)


def parse_when(when: str, timezone: str, now: datetime) -> datetime:
    """Parse a future local minute and return its UTC instant."""
    value = when.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", value):
        raise ValueError("unreadable")
    try:
        local = datetime.strptime(value, "%Y-%m-%d %H:%M")
        due_at = occurrence_due(local.date(), local.strftime("%H:%M"), timezone)
    except ValueError as error:
        raise ValueError("unreadable") from error
    if due_at <= now:
        raise ValueError("past")
    return due_at


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def reschedule_for_zone(db_path: str, user_id: int, timezone: str) -> int:
    """Recompute every active task's UTC due time from its stored local date and time."""
    tasks = get_active_tasks(db_path, user_id)
    dues = [
        (task["id"], _stamp(occurrence_due(date.fromisoformat(task["local_date"]), task["local_time"], timezone)))
        for task in tasks
    ]
    set_task_dues(db_path, user_id, dues)
    logger.info(f"schedule: user {user_id} — {len(dues)} active task(s) recomputed for the new zone")
    return len(dues)


def format_day(day: date, language: str, with_month: bool = True) -> str:
    """Format a day using Tabris's localized weekday and month names."""
    weekday, month = WEEKDAYS[language][day.weekday()], MONTHS[language][day.month - 1]
    if language == "es":
        return f"{weekday} {day.day}" + (f" de {month}" if with_month else "")
    return f"{weekday}, {month} {day.day}"


def _refuse(user_id: int, kind: str, reason: str) -> str:
    logger.info(f"schedule: user {user_id} — refused, {kind}")
    return NOT_SCHEDULED + reason


def _last_for_until(first: date, until: date, local_time: str, days: str, timezone: str) -> date:
    chosen = set(days.split(","))
    zone = ZoneInfo(timezone)
    current = until
    while current > first:
        if DAY_NAMES[current.weekday()] in chosen:
            due = occurrence_due(current, local_time, timezone)
            if due.astimezone(zone).date() == current:
                return current
        current -= timedelta(days=1)
    return first


def _last_for_times(first: date, days: str, times: int) -> date:
    offsets = sorted((DAY_NAMES.index(name) - first.weekday()) % 7 for name in days.split(","))
    weeks, remainder = divmod(times - 1, len(offsets))
    return first + timedelta(days=7 * weeks + offsets[remainder])


def _recurrence_text(days: str, language: str) -> str:
    names = [WEEKDAYS_PLURAL[language][DAY_NAMES.index(name)] for name in days.split(",")]
    if len(names) == 7:
        return msg("task_every_day", language)
    joined = f" {msg('task_and', language)} ".join(names) if len(names) == 2 else (
        f", ".join(names[:-1]) + f" {msg('task_and', language)} {names[-1]}"
    ) if len(names) > 2 else names[0]
    return msg("task_on_days", language, days=joined)


def _confirmation(task: dict, language: str, timezone: str, count: int) -> str:
    first = date.fromisoformat(task["local_date"])
    days = task["days"]
    last = (
        _last_for_until(first, date.fromisoformat(task["until_date"]), task["local_time"], days, timezone)
        if task["until_date"] else
        _last_for_times(first, days, task["times"]) if task["times"] is not None else None
    ) if days is not None else None
    if days is None or last == first:
        return msg(
            "task_once_confirmation", language, text=task["text"], date=format_day(first, language),
            time=task["local_time"], count=count, limit=MAX_ACTIVE_TASKS,
        )
    if last is None:
        span = msg("task_starting", language, first=format_day(first, language))
    else:
        same_month = first.year == last.year and first.month == last.month
        span = msg(
            "task_from_to", language,
            first=format_day(first, language, not (language == "es" and same_month)),
            last=format_day(last, language),
        )
    return msg(
        "task_recurring_confirmation", language, text=task["text"],
        recurrence=_recurrence_text(days, language), time=task["local_time"], span=span,
        count=count, limit=MAX_ACTIVE_TASKS,
    )


def recount_confirmations(
    db_path: str, user_id: int, language: str, timezone: str, confirmations: dict[int, str]
) -> None:
    """Refresh confirmations against the user's active tasks at the end of a turn."""
    active = get_active_tasks(db_path, user_id)
    active_by_id = {task["id"]: task for task in active}
    for task_id in list(confirmations):
        task = active_by_id.get(task_id)
        if task is None:
            del confirmations[task_id]
        else:
            confirmations[task_id] = _confirmation(task, language, timezone, len(active))


def schedule_reminder(
    db_path: str, session, timezone: str, confirmations: dict[int, str], text: str, when: str,
    days: list[str] | None = None, until: str | None = None, times: int | None = None,
    now: datetime | None = None,
) -> str:
    """Store a validated reminder and prepare its code-written confirmation."""
    text = text.strip()
    if not any(char.isprintable() and not char.isspace() for char in text):
        return _refuse(session.user_id, "empty", "the text is empty.")
    if len(text) > MAX_TASK_CHARS:
        return _refuse(session.user_id, "too_long", f"the text is longer than {MAX_TASK_CHARS} characters.")
    try:
        due_at = parse_when(when, timezone, now if now is not None else datetime.now(dt_timezone.utc))
    except ValueError as error:
        kind = str(error)
        reason = (
            "`when` must be the user's local time written YYYY-MM-DD HH:MM. Ask the user for the date and time."
            if kind == "unreadable" else
            f"{when} is not after the user's current local time. Ask the user for a time in the future."
        )
        return _refuse(session.user_id, kind, reason)
    if days == []:
        return _refuse(session.user_id, "days_empty", "`days` is empty: leave it out for a reminder sent once.")
    if days is not None and any(not isinstance(item, str) or item not in DAY_NAMES for item in days):
        return _refuse(session.user_id, "unknown_day", "`days` may hold only mon, tue, wed, thu, fri, sat, sun.")
    if (until is not None or times is not None) and days is None:
        return _refuse(session.user_id, "end_without_days", "`until` and `times` need `days`; a reminder sent once has no end.")
    if until is not None and times is not None:
        return _refuse(session.user_id, "until_and_times", "give `until` or `times`, not both.")
    if times is not None and times < 1:
        return _refuse(session.user_id, "times_below_one", "`times` must be 1 or more.")
    until_day = None
    if until is not None:
        try:
            if not isinstance(until, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
                raise ValueError
            until_day = date.fromisoformat(until)
        except ValueError:
            return _refuse(session.user_id, "until_unreadable", "`until` must be a local date written YYYY-MM-DD.")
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
            first, first_due = _find_occurrence(local.date(), local_time, stored_days, timezone)
            if until_day is not None and until_day < first:
                return _refuse(
                    session.user_id, "until_before_first",
                    f"`until` {until} is before the first time it would be sent, {first:%Y-%m-%d}. Ask the user for a later end date.",
                )
            last = _last_for_until(first, until_day, local_time, stored_days, timezone) if until_day else (
                _last_for_times(first, stored_days, times) if times is not None else None
            )
        except OverflowError:
            return _refuse(session.user_id, "too_far", "the last time it would be sent falls after 9999-12-31.")
        local_date = first.isoformat()
        due_at = first_due
        end = f", until {until}" if until is not None else f", {times} times" if times is not None else ""
    result = add_scheduled_task(
        db_path, session.user_id, text, session.channel, session.key, local_date, local_time,
        _stamp(due_at), max_active=MAX_ACTIVE_TASKS, days=stored_days, until_date=until, times=times,
    )
    if result is None:
        return _refuse(session.user_id, "limit", f"the user already has {MAX_ACTIVE_TASKS} active tasks.")
    task_id, active, created = result
    confirmation_task = {
        "text": text, "local_date": local_date, "local_time": local_time, "days": stored_days,
        "until_date": until, "times": times,
    }
    confirmations[task_id] = _confirmation(confirmation_task, session.language, timezone, active)
    if created:
        logger.info(f"schedule: user {session.user_id} — task {task_id} stored, {active} active")
        if stored_days is not None:
            return f"Scheduled task [{task_id}] repeating on {stored_days}, first on {local_date} {local_time} local time{end}. The code adds the confirmation to your reply."
        return f"Scheduled task [{task_id}] for {local_date} {local_time} local time. The code adds the confirmation to your reply."
    logger.info(f"schedule: user {session.user_id} — task {task_id} asked again, nothing stored")
    if stored_days is not None:
        return f"{ALREADY_SCHEDULED}[{task_id}] repeating on {stored_days}, next on {local_date} {local_time} local time{end}; nothing new was stored. The code adds the confirmation to your reply."
    return f"{ALREADY_SCHEDULED}[{task_id}] for {local_date} {local_time} local time; nothing new was stored. The code adds the confirmation to your reply."


def end_with_confirmations(reply: str, confirmations: dict[int, str]) -> str:
    """Append each stored task confirmation after the reply."""
    return "\n\n".join(part for part in (reply, *confirmations.values()) if part)


def claim_due(db_path: str, channel: str, now: datetime, key: str | None = None) -> list[dict]:
    """Claim this channel's due reminders and drop tasks whose destination was unlinked."""
    tasks = claim_due_tasks(
        db_path, channel, _stamp(now), _stamp(now - timedelta(minutes=CLAIM_STALE_MINUTES)), key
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
    index, passed = task["occurrences"] + 1, 0
    until = date.fromisoformat(task["until_date"]) if task.get("until_date") else None
    while task.get("times") is None or index + 1 <= task["times"]:
        next_day, next_due = next_occurrence(day, task["local_time"], task["days"], task["timezone"])
        if (until is not None and next_day > until) or next_due > now:
            break
        day, due = next_day, next_due
        index += 1
        passed += 1
    current.update(local_date=day.isoformat(), due_at=_stamp(due), passed=passed)
    return current


def count_refusal(db_path: str, task: dict, now: datetime) -> int | None:
    """Count a permanent refusal and drop the task after the configured limit."""
    return count_task_refusal(db_path, task["id"], MAX_SEND_ATTEMPTS, _stamp(now))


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
        if not finished:
            next_day, next_due = next_occurrence(
                date.fromisoformat(task["local_date"]), task["local_time"], task["days"], timezone
            )
            finished = bool(task.get("until_date") and next_day > date.fromisoformat(task["until_date"]))
        if finished:
            changed, message_id = finish_task(db_path, task["id"], _stamp(now), message=text, occurrences=sent)
        else:
            changed, message_id = advance_task(db_path, task["id"], sent, next_day.isoformat(), _stamp(next_due), message=text)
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
