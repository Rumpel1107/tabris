import re
import time
import unicodedata
from dataclasses import dataclass, field

import config


@dataclass
class Session:
    user_id: int | None = None
    language: str = "en"
    onboarding_step: str | None = None
    conversation_history: list = field(default_factory=list)
    exchange_count: int = 0
    last_trigger_time: float = field(default_factory=time.time)
    last_analyzed_index: int = 0
    last_turn_message_ids: list = field(default_factory=list)
    images: dict = field(default_factory=dict)
    rate_tokens: float = 0.0
    rate_last_refill: float = 0.0
    channel: str = ""
    key: str = ""
    pending_name: str = ""
    pending_location: str = ""
    pending_city: str = ""
    pending_timezone: str = ""
    offer_answered: bool = False
    offer_made: bool = False
    stored_naming_agent: bool = False


def get_or_create_session(sessions, channel, key, user_id=None, language="en"):
    session_key = (channel, key)
    if session_key not in sessions:
        sessions[session_key] = Session(user_id=user_id, language=language, channel=channel, key=key)
    return sessions[session_key]


NOT_OFFERED = (
    f"a reminder that names {config.AGENT_NAME} is stored only once the user says yes to it. "
    "Do not call schedule_task again in this turn: offer the reminder in your reply, with its text and time, "
    "and wait for the user's yes."
)


def names_agent(text: str) -> bool:
    """Return whether text names the configured agent as a whole word."""
    name = config.AGENT_NAME.casefold()
    pattern = rf"\b{re.escape(name)}\b"
    return re.search(pattern, unicodedata.normalize("NFC", text).casefold()) is not None


def offers_reminder(reply: str) -> bool:
    """Return whether a reply offers a reminder by asking the agent."""
    name = config.AGENT_NAME.casefold()
    pattern = rf"\b(?:pídele\s+a|ask)\s+{re.escape(name)}\b"
    return re.search(pattern, unicodedata.normalize("NFC", reply).casefold()) is not None


def open_offer_turn(session: Session) -> None:
    """Carry the previous offer into this turn and clear its pending state."""
    session.offer_answered = session.offer_made
    session.offer_made = False
    session.stored_naming_agent = False


def close_offer_turn(session: Session, reply: str) -> None:
    """Remember an offer the model made in its reply for the next turn."""
    session.offer_made = session.offer_made or (not session.stored_naming_agent and offers_reminder(reply))


def note_stored(session: Session, text: str) -> None:
    """Remember that this turn stored a reminder whose text names the agent."""
    session.stored_naming_agent = session.stored_naming_agent or names_agent(text)


def refuse_unoffered(session: Session, text: str) -> bool:
    """Refuse a reminder naming the agent unless this turn answers its offer."""
    if names_agent(text) and not session.offer_answered:
        session.offer_made = True
        return True
    return False
