import config
import logging
import re
import unicodedata

from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from core.account import retention_cutoff
from core.db import get_messages_since
from core.prompt import HISTORY_CUT_MARK, fence_tool_output, stamp_time

logger = logging.getLogger(__name__)

NO_MATCH = "No stored message matches."
NO_WORDS = "Nothing was searched: give at least one word or a date to look for."
BAD_DATE = "Nothing was searched: {name} must be a date written as YYYY-MM-DD."
REVERSED_RANGE = "Nothing was searched: from_date is after to_date."
OUTSIDE_WINDOW = "Nothing was searched: only the last {days} days, today included, are kept."
SEPARATOR = "\n\n"
CUT_NOTE = "\n[… the rest of message #{id} was cut]"

SEARCH_CONVERSATION_TOOL = {
    "type": "function",
    "function": {
        "name": "search_conversation",
        "description": (
            f"Search your earlier conversation with this user — their messages and your replies from the last {config.MESSAGE_RETENTION_DAYS} days — "
            "for words, for a date or a range of dates, or both, and get back the matching messages whole, newest first, each with its time, its id and who said it. "
            "Use it when the user asks about something you discussed before that is not in the conversation in front of you, "
            f"or when a message in front of you ends with '{HISTORY_CUT_MARK.strip()}' and the user asks about its missing part. "
            "Send the few distinctive words to look for, not a sentence: a message matches only when it contains every word, ignoring case and accents. "
            f"Dates are the user's own calendar days, written YYYY-MM-DD; work them out from the date and time in front of you. For one day, send it as both from_date and to_date; from_date alone searches up to today, to_date alone from the oldest message kept. Only the last {config.MESSAGE_RETENTION_DAYS} days, today included, are kept: a date range wholly outside them is refused. Words and dates narrow each other. "
            "Examples: '¿cuánta harina llevaba la receta que me diste?' → query 'harina'; 'what was the name of the hotel I told you about?' → query 'hotel'; '¿de qué hablamos ayer?' → from_date and to_date both yesterday's date; 'what did I tell you about the trip last week?' → query 'trip', from_date and to_date the first and last days of last week. "
            "If it answers that no stored message matches, tell the user you found nothing; never fill the gap from memory."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The words to look for, separated by spaces"},
                "from_date": {"type": "string", "description": "First local day to search, YYYY-MM-DD"},
                "to_date": {"type": "string", "description": "Last local day to search, inclusive, YYYY-MM-DD"},
            },
            "required": [],
        },
    },
}

def normalise(text: str) -> str:
    """Remove accents and case distinctions from text."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()

def query_words(query: str) -> list[str]:
    """Split a query into nonempty words after normalising it."""
    return [word for word in re.split(r"[\W_]+", normalise(query)) if word]

def matches(words: list[str], text: str) -> bool:
    """Whether every query word occurs in the nonempty text."""
    normalised = normalise(text)
    return bool(words and normalised) and all(word in normalised for word in words)

def parse_day(text: str) -> date | None:
    """Parse a date only when it is written as YYYY-MM-DD."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None

def local_day_bounds(day: date, timezone: str) -> tuple[str, str]:
    """Return the UTC start and exclusive end of a local calendar day."""
    zone = ZoneInfo(timezone)
    start = datetime.combine(day, time(0), tzinfo=zone).astimezone(dt_timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=zone).astimezone(dt_timezone.utc)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")

def fit_results(entries: list[tuple[int, str]], max_results: int, max_chars: int) -> tuple[str, int]:
    """Fit newest rendered results under the model's character limit, cutting at most one."""
    budget = max_chars - len(fence_tool_output(""))
    text = ""
    count = 0
    for message_id, entry in entries[:max_results]:
        sep = SEPARATOR if text else ""
        if len(text) + len(sep) + len(entry) <= budget:
            text += sep + entry
            count += 1
            continue
        note = CUT_NOTE.format(id=message_id)
        room = budget - len(text) - len(sep) - len(note)
        if count and room <= 0:
            break
        text += sep + entry[:max(room, 0)] + note
        count += 1
        break
    return text, count

def search_conversation(db_path: str, user_id: int, timezone: str, query: str = "", from_date: str = "", to_date: str = "", now: datetime | None = None) -> str:
    """Search this user's retained messages by words or dates and return the newest matches."""
    from_day = parse_day(from_date) if from_date != "" else None
    to_day = parse_day(to_date) if to_date != "" else None
    if from_date != "" and from_day is None:
        logger.info("recall: refused, a date was malformed")
        return BAD_DATE.format(name="from_date")
    if to_date != "" and to_day is None:
        logger.info("recall: refused, a date was malformed")
        return BAD_DATE.format(name="to_date")
    words = query_words(query)
    if not words and from_day is None and to_day is None:
        logger.info("recall: refused, no words to search for")
        return NO_WORDS
    if from_day is not None and to_day is not None and from_day > to_day:
        logger.info("recall: refused, the start date is after the end date")
        return REVERSED_RANGE

    cutoff = retention_cutoff(now)
    zone = ZoneInfo(timezone)
    today = (now or datetime.now(dt_timezone.utc)).astimezone(zone).date()
    oldest = datetime.fromisoformat(cutoff).replace(tzinfo=dt_timezone.utc).astimezone(zone).date()
    # compared as days before any conversion: a calendar-edge date never reaches the arithmetic
    if (from_day is not None and from_day > today) or (to_day is not None and to_day < oldest):
        logger.info("recall: refused, the dates are outside the kept days")
        return OUTSIDE_WINDOW.format(days=config.MESSAGE_RETENTION_DAYS)
    from_day = max(from_day, oldest) if from_day is not None else oldest
    to_day = min(to_day, today) if to_day is not None else today
    since = max(cutoff, local_day_bounds(from_day, timezone)[0])
    until = local_day_bounds(to_day, timezone)[1]
    if since >= until:
        logger.info("recall: refused, the dates are outside the kept days")
        return OUTSIDE_WINDOW.format(days=config.MESSAGE_RETENTION_DAYS)

    rows = get_messages_since(db_path, user_id, since)
    entries = []
    for row in rows:
        if len(entries) == config.RECALL_MAX_RESULTS:
            break
        if row["created_at"] >= until:
            continue
        if words and not matches(words, row["content"]):
            continue
        if not words and not row["content"].strip():
            continue
        who = "user" if row["role"] == "user" else "Tabris"
        when = datetime.fromisoformat(row["created_at"]).replace(tzinfo=dt_timezone.utc)
        rendered = stamp_time(f"#{row['id']} {who}: {row['content']}", when, timezone)
        entries.append((row["id"], rendered))

    text, count = fit_results(entries, config.RECALL_MAX_RESULTS, config.RECALL_MAX_CHARS)
    logger.info(f"recall: {count} result(s) returned")
    return text if count else NO_MATCH
