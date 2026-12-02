import config
import logging
import re
import unicodedata

from datetime import datetime, timezone as dt_timezone

from core.account import retention_cutoff
from core.db import get_messages_since
from core.prompt import fence_tool_output, stamp_time

logger = logging.getLogger(__name__)

NO_MATCH = "No stored message matches."
NO_WORDS = "Nothing was searched: give at least one word to look for."
SEPARATOR = "\n\n"
CUT_NOTE = "\n[… the rest of message #{id} was cut]"

SEARCH_CONVERSATION_TOOL = {
    "type": "function",
    "function": {
        "name": "search_conversation",
        "description": (
            f"Search your earlier conversation with this user — their messages and your replies from the last {config.MESSAGE_RETENTION_DAYS} days — "
            "for words, and get back the matching messages whole, newest first, each with its time, its id and who said it. "
            "Use it when the user asks about something you discussed before that is not in the conversation in front of you, "
            "or when a message in front of you ends with '[… the rest of this message was cut]' and the user asks about its missing part. "
            "Send the few distinctive words to look for, not a sentence: a message matches only when it contains every word, ignoring case and accents. "
            "Examples: '¿cuánta harina llevaba la receta que me diste?' → query 'harina'; 'what was the name of the hotel I told you about?' → query 'hotel'. "
            "If it answers that no stored message matches, tell the user you found nothing; never fill the gap from memory."
        ),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "The words to look for, separated by spaces"}},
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

def search_conversation(db_path: str, user_id: int, timezone: str, query: str = "", now: datetime | None = None) -> str:
    """Search this user's retained messages by words and return the newest matches."""
    words = query_words(query)
    if not words:
        logger.info("recall: refused, no words to search for")
        return NO_WORDS

    rows = get_messages_since(db_path, user_id, retention_cutoff(now))
    entries = []
    for row in rows:
        if not matches(words, row["content"]):
            continue
        who = "user" if row["role"] == "user" else "Tabris"
        when = datetime.fromisoformat(row["created_at"]).replace(tzinfo=dt_timezone.utc)
        rendered = stamp_time(f"#{row['id']} {who}: {row['content']}", when, timezone)
        entries.append((row["id"], rendered))

    text, count = fit_results(entries, config.RECALL_MAX_RESULTS, config.RECALL_MAX_CHARS)
    logger.info(f"recall: {count} result(s) returned")
    return text if count else NO_MATCH
