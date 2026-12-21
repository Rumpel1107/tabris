import config
import logging
import os
import uuid
from datetime import datetime, timezone

from core.strings import msg

from core import memory_manager
from core.conversation import route_message, safe_handle_turn
from core.db import find_user_by_key, get_messages, get_user, init_db
from core.onboarding import advance_onboarding
from core.prompt import history_entry, load_persona
from core.schedule import (
    claim_due,
    count_refusal,
    forget_unrecorded,
    keep_unrecorded,
    kept_unrecorded,
    record_delivery,
    refusal_status,
    reminder_text,
)
from core.session import get_or_create_session
from core.version import describe
from core.zones import require_zone_tables

logger = logging.getLogger(__name__)


def deliver_due(db_path: str, sessions: dict, key: str, now: datetime | None = None) -> None:
    """Print this terminal's due reminders and record each one."""
    if now is None:
        now = datetime.now(timezone.utc)
    for task, text, sent_at in kept_unrecorded("cli", key):
        try:
            record_delivery(db_path, sessions, task, text, sent_at)
        except Exception as error:
            keep_unrecorded(task, text, sent_at, error)
        else:
            forget_unrecorded(task["id"])
    try:
        tasks = claim_due(db_path, "cli", now, key=key)
    except Exception:
        logger.exception("delivery pass failed")
        return
    for task in tasks:
        try:
            text = reminder_text(task, now)
        except Exception as error:
            try:
                status = refusal_status(count_refusal(db_path, task, now))
            except Exception:
                status = "release failed, claim kept"
            logger.warning(f"schedule: user {task['user_id']} — task {task['id']} not shown, {type(error).__name__}; {status}")
            continue
        print(text)
        try:
            record_delivery(db_path, sessions, task, text, now)
        except Exception as error:
            keep_unrecorded(task, text, now, error)


# --- Channel identity ---
def get_client_key(path=config.CLIENT_ID_PATH):
    if os.path.exists(path):
        with open(path, "r") as key_file:
            return key_file.read().strip()
    key = str(uuid.uuid4())
    with open(path, "w") as key_file:
        key_file.write(key)
    os.chmod(path, 0o600)
    return key

# --- Main conversation loop ---
def chat():
    db_path = config.DB_PATH
    init_db(db_path)

    key = get_client_key()
    user = find_user_by_key(db_path, "cli", key)

    sessions = {}
    session = get_or_create_session(
        sessions,
        "cli",
        key,
        user["id"] if user else None,
        user["language"] if user else "en",
    )

    print(msg("startup", session.language, agent=config.AGENT_NAME, exit_cmd=msg("exit_command", session.language)))

    while session.user_id is None:
        user_input = input(msg("user_prompt", session.language))
        if not user_input.strip():
            continue
        print(advance_onboarding(session, user_input, db_path))

    persona = load_persona()
    past_messages = get_messages(db_path, session.user_id, limit=config.MAX_HISTORY * 2)
    user_row = get_user(db_path, session.user_id)
    user_timezone = user_row["timezone"] if user_row else "UTC"
    session.conversation_history = [
        history_entry(message["role"], message["content"], message["created_at"], user_timezone, message["id"])
        for message in past_messages
    ]

    session.last_analyzed_index = len(session.conversation_history)

    while True:
        deliver_due(db_path, sessions, key)
        user_input = input(msg("user_prompt", session.language))

        if not user_input.strip():
            continue

        role = route_message(user_input)

        if role == "exit":
            if session.last_analyzed_index < len(session.conversation_history):
                distillation = memory_manager.analyze_memory(session.conversation_history, db_path, session.user_id, language=session.language, watermark=session.last_analyzed_index)
                memory_manager.apply_distillation(db_path, session.user_id, distillation)
            break

        reply = safe_handle_turn(session, user_input, role, db_path, persona)

        print(msg("agent_reply", session.language, agent=config.AGENT_NAME, role=role, reply=reply))


if __name__ == "__main__":
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    logging.getLogger(__name__).info("starting Tabris %s on the command line", describe(config.BASE_DIR))
    require_zone_tables()
    chat()
