from array import array
import contextlib
import logging
import os
import secrets
import sqlite3

import config

logger = logging.getLogger(__name__)

_LINK_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"   # no 0/O/1/I/L to avoid ambiguity when typed

def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute(f"PRAGMA busy_timeout = {config.DB_BUSY_TIMEOUT_MS}") # PRAGMA does not accept bound parameters, hence the interpolation; the value from the system, not user input
    conn.row_factory = sqlite3.Row
    return conn

def init_db(db_path):
    directory = os.path.dirname(db_path)
    if directory:
        os.makedirs(directory, mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)  # makedirs' mode only applies on creation; an existing directory keeps its own
    with contextlib.closing(_connect(db_path)) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT NOT NULL,
                language   TEXT NOT NULL DEFAULT 'en',
                location   TEXT NOT NULL DEFAULT '',
                timezone   TEXT NOT NULL DEFAULT 'UTC',
                deactivated_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            
            CREATE TABLE IF NOT EXISTS facts (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(id),
                content    TEXT NOT NULL,
                is_active  INTEGER NOT NULL DEFAULT 1,
                retired_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            -- no AUTOINCREMENT: the id is taken from the facts' counter (item 35q, D13)
            -- ON DELETE CASCADE: the account erase of a tag before 35q does not know this table
            CREATE TABLE IF NOT EXISTS instructions (
                id         INTEGER PRIMARY KEY,
                user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                content    TEXT NOT NULL,
                is_active  INTEGER NOT NULL DEFAULT 1,
                retired_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(id),
                role       TEXT NOT NULL,
                content    TEXT NOT NULL,
                attachment TEXT,
                is_active  INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            -- message_id has no foreign key: the 30-day purge deletes messages, the link keeps its date (question 7)
            -- ON DELETE CASCADE: the account erase of a tag before 35g does not know this table
            CREATE TABLE IF NOT EXISTS fact_links (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                fact_id         INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
                related_fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
                relation        TEXT NOT NULL,
                message_id      INTEGER,
                created_at      TEXT NOT NULL DEFAULT (datetime('now'))
            );

            -- ON DELETE CASCADE: the account erase of a tag before item 66 does not know this table
            CREATE TABLE IF NOT EXISTS fact_vectors (
                fact_id    INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
                user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                model      TEXT NOT NULL,
                vector     BLOB NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (fact_id, model)
            );
            
            CREATE TABLE IF NOT EXISTS user_channels (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(id),
                channel    TEXT NOT NULL,
                key        TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(channel, key)
            );
            
            CREATE TABLE IF NOT EXISTS link_codes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                code       TEXT NOT NULL UNIQUE,
                user_id    INTEGER NOT NULL REFERENCES users(id),
                expires_at TEXT NOT NULL,
                used       INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            -- ON DELETE CASCADE: the account erase of a tag before this table does not know it
            CREATE TABLE IF NOT EXISTS scheduled_tasks (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind        TEXT NOT NULL DEFAULT 'reminder',
                text        TEXT NOT NULL,
                channel     TEXT NOT NULL,
                key         TEXT NOT NULL,
                local_date  TEXT NOT NULL,
                local_time  TEXT NOT NULL,
                due_at      TEXT NOT NULL,
                days        TEXT,
                until_date  TEXT,
                times       INTEGER,
                occurrences INTEGER NOT NULL DEFAULT 0,
                state       TEXT NOT NULL DEFAULT 'active',
                done_at     TEXT,
                attempts    INTEGER NOT NULL DEFAULT 0,
                claimed_at  TEXT,
                created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                every_minutes INTEGER,
                window_start TEXT,
                window_end TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_scheduled_tasks_due ON scheduled_tasks(state, due_at);

            CREATE UNIQUE INDEX IF NOT EXISTS idx_facts_active_content ON facts(user_id, content) WHERE is_active=1;
        """)
        existing = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        if "location" not in existing:
            conn.execute("ALTER TABLE users ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        if "timezone" not in existing:
            conn.execute("ALTER TABLE users ADD COLUMN timezone TEXT NOT NULL DEFAULT 'UTC'")
        if "deactivated_at" not in existing:
            conn.execute("ALTER TABLE users ADD COLUMN deactivated_at TEXT")
        conn.commit()
        facts_cols = {row[1] for row in conn.execute("PRAGMA table_info(facts)")}
        if "retired_at" not in facts_cols:
            conn.execute("ALTER TABLE facts ADD COLUMN retired_at TEXT")
        messages_cols = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
        if "attachment" not in messages_cols:
            conn.execute("ALTER TABLE messages ADD COLUMN attachment TEXT")
        task_cols = {row[1] for row in conn.execute("PRAGMA table_info(scheduled_tasks)")}
        for name in ("every_minutes", "window_start", "window_end"):
            if name not in task_cols:
                conn.execute(f"ALTER TABLE scheduled_tasks ADD COLUMN {name} " + ("INTEGER" if name == "every_minutes" else "TEXT"))
        conn.commit()
    os.chmod(db_path, 0o600)  # sqlite creates the file with the process umask, which is not restrictive enough for personal data

def create_user(db_path, name, language="en", location="", timezone="UTC"):
    with contextlib.closing(_connect(db_path)) as conn:
        cursor = conn.execute(
            "INSERT INTO users (name, language, location, timezone) VALUES (?, ?, ?, ?)",
            (name, language, location, timezone)
        )
        user_id = cursor.lastrowid
        conn.commit()
        return user_id

def create_user_with_channel(db_path: str, name: str, channel: str, key: str, language: str = "en", location: str = "", timezone: str = "UTC") -> int:
    """Create a user and the channel that reaches them in one transaction: a user without a channel is unreachable."""
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                "INSERT INTO users (name, language, location, timezone) VALUES (?, ?, ?, ?)",
                (name, language, location, timezone)
            )
            user_id = cursor.lastrowid
            conn.execute(
                "INSERT INTO user_channels (user_id, channel, key) VALUES (?, ?, ?)",
                (user_id, channel, key)
            )
        return user_id

def get_user(db_path, user_id):
    with contextlib.closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE id=?",
            (user_id,)
        ).fetchone()
        return dict(row) if row else None

def save_fact(db_path, user_id, content):
    with contextlib.closing(_connect(db_path)) as conn:
        cursor = conn.execute(
            "INSERT INTO facts (user_id, content) VALUES (?, ?)",
            (user_id, content)
        )
        fact_id = cursor.lastrowid
        conn.commit()
        return fact_id

def get_facts(db_path, user_id):
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT * FROM facts WHERE user_id=? AND is_active=1 ORDER BY created_at, id",
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]

def save_fact_vectors(db_path: str, user_id: int, model: str, pairs: list[tuple[int, list[float]]]) -> int:
    """Store vectors for facts owned by one user, ignoring duplicates and other owners' facts."""
    written = 0
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            for fact_id, vector in pairs:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO fact_vectors (fact_id, user_id, model, vector) "
                    "SELECT id, user_id, ?, ? FROM facts WHERE id=? AND user_id=?",
                    (model, array("f", vector).tobytes(), fact_id, user_id),
                )
                written += cursor.rowcount
    return written

def get_facts_without_vector(db_path: str, user_id: int, model: str, limit: int) -> list[dict]:
    """Return the newest active facts without a vector for the selected model."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT f.id, f.content FROM facts f WHERE f.user_id=? AND f.is_active=1 "
            "AND NOT EXISTS (SELECT 1 FROM fact_vectors v WHERE v.fact_id=f.id "
            "AND v.user_id=f.user_id AND v.model=?) ORDER BY f.created_at DESC, f.id DESC LIMIT ?",
            (user_id, model, limit),
        ).fetchall()
        return [dict(row) for row in rows]

def get_fact_vectors(db_path: str, user_id: int, model: str) -> dict[int, list[float]]:
    """Return the selected model's vectors for this user's active facts."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT v.fact_id, v.vector FROM fact_vectors v JOIN facts f "
            "ON f.id=v.fact_id AND f.user_id=v.user_id "
            "WHERE v.user_id=? AND v.model=? AND f.is_active=1",
            (user_id, model),
        ).fetchall()
        return {row["fact_id"]: list(array("f", row["vector"])) for row in rows}

def save_instruction(db_path: str, user_id: int, content: str) -> int:
    """Store a standing instruction under the next number of the facts' own counter, so one number names one item (item 35q, D13)."""
    with contextlib.closing(_connect(db_path)) as conn:
        conn.isolation_level = None
        # the lock comes before the read: a fact written meanwhile commits first, and the number counts past it
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='facts'").fetchone()
            instruction_id = (row["seq"] if row else 0) + 1
            if row:
                conn.execute("UPDATE sqlite_sequence SET seq=? WHERE name='facts'", (instruction_id,))
            else:
                # no fact was ever stored, so the counter save_fact reads does not exist yet
                conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('facts', ?)", (instruction_id,))
            conn.execute(
                "INSERT INTO instructions (id, user_id, content) VALUES (?, ?, ?)",
                (instruction_id, user_id, content)
            )
            # counted inside the transaction: a save the journal cannot count is no save
            held = conn.execute(
                "SELECT COUNT(*) FROM instructions WHERE user_id=? AND is_active=1", (user_id,)
            ).fetchone()[0]
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    logger.info(f"instructions: user {user_id} holds {held}")
    if held > config.INSTRUCTIONS_WARN_AT:
        logger.warning(f"instructions: user {user_id} holds {held}, past the warning line of {config.INSTRUCTIONS_WARN_AT}")
    return instruction_id

def get_instructions(db_path: str, user_id: int) -> list[dict]:
    """Return the user's active instructions, oldest first."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT * FROM instructions WHERE user_id=? AND is_active=1 ORDER BY id",
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]

def retire_instruction(db_path: str, user_id: int, instruction_id: int) -> None:
    """Retire one instruction, scoped to its owner; nothing is deleted."""
    with contextlib.closing(_connect(db_path)) as conn:
        conn.execute(
            "UPDATE instructions SET is_active=0, retired_at=datetime('now') WHERE id=? AND user_id=?",
            (instruction_id, user_id)
        )
        conn.commit()

def save_message(db_path, user_id, role, content, attachment=None) -> int:
    with contextlib.closing(_connect(db_path)) as conn:
        cursor = conn.execute(
            "INSERT INTO messages (user_id, role, content, attachment) VALUES (?, ?, ?, ?)",
            (user_id, role, content, attachment)
        )
        conn.commit()
        return cursor.lastrowid

def deactivate_message(db_path: str, user_id: int, message_id: int) -> None:
    """Retire a message so it no longer belongs to the conversation, scoped to its owner."""
    with contextlib.closing(_connect(db_path)) as conn:
        conn.execute(
            "UPDATE messages SET is_active=0 WHERE id=? AND user_id=?",
            (message_id, user_id)
        )
        conn.commit()

def delete_messages_before(db_path: str, cutoff: str) -> int:
    """Erase every message stored before `cutoff` and return how many were erased."""
    with contextlib.closing(_connect(db_path)) as conn:
        # Retired messages go too: is_active=0 says a turn left the conversation, not that its text did.
        cursor = conn.execute("DELETE FROM messages WHERE created_at < ?", (cutoff,))
        conn.commit()
        return cursor.rowcount

def get_messages(db_path, user_id, limit=20):
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            """SELECT * FROM messages WHERE user_id=? AND is_active=1
            ORDER BY id DESC LIMIT ?""",
            (user_id, limit)
        ).fetchall()
        return list(reversed([dict(row) for row in rows]))

def get_messages_since(db_path: str, user_id: int, since: str) -> list[dict]:
    """Return this user's active messages at or after a UTC timestamp, newest first."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            """SELECT id, role, content, created_at FROM messages
            WHERE user_id=? AND is_active=1 AND created_at>=?
            ORDER BY created_at DESC, id DESC""",
            (user_id, since)
        ).fetchall()
        return [dict(row) for row in rows]

def get_last_message_time(db_path: str, user_id: int) -> str | None:
    """Return when this user's newest message was stored (UTC), retired ones included."""
    with contextlib.closing(_connect(db_path)) as conn:
        row = conn.execute(
            "SELECT MAX(created_at) FROM messages WHERE user_id=?",
            (user_id,)
        ).fetchone()
        return row[0]

def update_user_profile(db_path, user_id, name=None, language=None, location=None, timezone=None):
    """Update only the fields given; anything left as None keeps its stored value."""
    updates = {
        column: value
        for column, value in (("name", name), ("language", language),
                              ("location", location), ("timezone", timezone))
        if value is not None
    }
    if not updates:
        return
    # Column names come from the tuple above, never from a caller's string.
    assignments = ", ".join(f"{column} = ?" for column in updates)
    with contextlib.closing(_connect(db_path)) as conn:
        conn.execute(
            f"UPDATE users SET {assignments} WHERE id = ?",
            (*updates.values(), user_id)
        )
        conn.commit()

def retire_fact(db_path: str, user_id: int, fact_id: int, links: list[tuple[int, str, int | None]]) -> bool:
    """Retire one active fact of the user and record what replaced it, in one transaction."""
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            related_ids = {related_id for related_id, _, _ in links}
            if related_ids:
                placeholders = ", ".join("?" for _ in related_ids)
                rows = conn.execute(
                    f"SELECT id FROM facts WHERE user_id = ? AND id IN ({placeholders})",
                    (user_id, *sorted(related_ids))
                ).fetchall()
                if {row["id"] for row in rows} != related_ids:
                    return False
            message_ids = {message_id for _, _, message_id in links if message_id is not None}
            valid_message_ids = set()
            if message_ids:
                placeholders = ", ".join("?" for _ in message_ids)
                rows = conn.execute(
                    f"SELECT id FROM messages WHERE user_id = ? AND id IN ({placeholders})",
                    (user_id, *sorted(message_ids))
                ).fetchall()
                valid_message_ids = {row["id"] for row in rows}
            update = conn.execute(
                "UPDATE facts SET is_active=0, retired_at=datetime('now') WHERE id=? AND user_id=? AND is_active=1",
                (fact_id, user_id)
            )
            if update.rowcount == 0:
                return False
            conn.executemany(
                "INSERT INTO fact_links (user_id, fact_id, related_fact_id, relation, message_id) VALUES (?, ?, ?, ?, ?)",
                [(user_id, fact_id, related_id, relation,
                  message_id if message_id is None or message_id in valid_message_ids else None)
                 for related_id, relation, message_id in links]
            )
            return True

def deactivate_fact(db_path, user_id, fact_id):
    retire_fact(db_path, user_id, fact_id, [])

def deactivate_user(db_path: str, user_id: int) -> None:
    """Mark a user as deactivated and expire any unused link code of theirs, atomically."""
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            conn.execute(
                "UPDATE users SET deactivated_at = datetime('now') WHERE id=?",
                (user_id,)
            )
            conn.execute(
                "UPDATE link_codes SET expires_at = datetime('now') WHERE user_id=? AND used=0",
                (user_id,)
            )

def reactivate_user(db_path: str, user_id: int) -> None:
    """Clear a user's deactivation mark so the account is served again."""
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            conn.execute(
                "UPDATE users SET deactivated_at = NULL WHERE id=?",
                (user_id,)
            )


def get_deactivated_users(db_path: str) -> list[dict]:
    """Return the id and deactivation date of every deactivated account, oldest request first."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, deactivated_at FROM users WHERE deactivated_at IS NOT NULL ORDER BY deactivated_at, id"
        ).fetchall()
        return [dict(row) for row in rows]


def delete_user_completely(db_path: str, user_id: int) -> None:
    """Erase every row belonging to one user, all of it or none of it.

    The only hard delete in the project (see CONTRIBUTING.md): a privacy deletion that
    only marked rows inactive would leave the data exactly where it was. Children go
    before the user row because the foreign keys point that way.
    """
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            conn.execute("DELETE FROM link_codes WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM user_channels WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM messages WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM fact_links WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM fact_vectors WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM facts WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM instructions WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM scheduled_tasks WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM users WHERE id=?", (user_id,))


def find_link_code(text: str) -> str | None:
    """Return the link code contained in the text, or None if no word in it is shaped like one."""
    for word in text.split():
        code = word.strip(".,;:!?()[]{}<>\"'").upper()
        if len(code) != 8 or any(char not in _LINK_CODE_ALPHABET for char in code):
            continue
        if any(char.isdigit() for char in code):
            return code
    return None


def create_link_code(db_path: str, user_id: int) -> str:
    """Generate a short single-use code that links another channel to this user_id, expiring any previous unused code of that user."""
    # Retries the rare all-letter draw so a code can never be mistaken for a name.
    while True:
        code = "".join(secrets.choice(_LINK_CODE_ALPHABET) for _ in range(8))
        if any(char.isdigit() for char in code):
            break
    with contextlib.closing(_connect(db_path)) as conn:
        # Runs before the INSERT so the new code is not caught by its own expiry.
        conn.execute(
            "UPDATE link_codes SET expires_at = datetime('now') WHERE user_id=? AND used=0",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO link_codes (code, user_id, expires_at) VALUES (?, ?, datetime('now', ?))",
            (code, user_id, f"{config.LINK_CODE_TTL_SECONDS} seconds"),
        )
        conn.commit()
    return code

def redeem_link_code(db_path: str, code: str, channel: str, key: str) -> int | None:
    """Redeem a link code: point (channel, key) to the code's user. Returns the user_id, or None if the code is invalid or the account is deactivated."""
    with contextlib.closing(_connect(db_path)) as conn:
        row = conn.execute(
            """SELECT link_codes.user_id FROM link_codes
            JOIN users ON users.id = link_codes.user_id
            WHERE link_codes.code=? AND link_codes.used=0
            AND link_codes.expires_at > datetime('now')
            AND users.deactivated_at IS NULL""",
            (code,),
        ).fetchone()
        if row is None:
            return None
        user_id = row["user_id"]
        conn.execute(
            "INSERT INTO user_channels (user_id, channel, key) VALUES (?, ?, ?)",
            (user_id, channel, key),
        )
        conn.execute("UPDATE link_codes SET used=1 WHERE code=?", (code,))
        conn.commit()
        return user_id

def register_user_channel(db_path, user_id, channel, key):
    with contextlib.closing(_connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO user_channels (user_id, channel, key) VALUES (?, ?, ?)",
            (user_id, channel, key)
        )
        conn.commit()

def get_user_channels(db_path: str, user_id: int) -> list[str]:
    """Return the names of the channels linked to a user, never their keys."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT channel FROM user_channels WHERE user_id=? ORDER BY id",
            (user_id,)
        ).fetchall()
        return [row["channel"] for row in rows]

def get_user_records(db_path: str, user_id: int) -> dict:
    """Return everything stored about one user, retired facts and inactive messages included, the fact vectors left out (rebuildable from the facts).

    Unlike get_facts/get_messages, which answer what the assistant should see, this answers
    what the database actually holds. Channel keys are deliberately left out.
    """
    with contextlib.closing(_connect(db_path)) as conn:
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        channels = conn.execute(
            "SELECT channel FROM user_channels WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        facts = conn.execute(
            "SELECT * FROM facts WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        instructions = conn.execute(
            "SELECT * FROM instructions WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        messages = conn.execute(
            "SELECT * FROM messages WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        fact_links = conn.execute(
            "SELECT * FROM fact_links WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        scheduled_tasks = conn.execute(
            "SELECT id, user_id, kind, text, channel, local_date, local_time, due_at, days, until_date, "
            "times, occurrences, every_minutes, window_start, window_end, state, done_at, attempts, claimed_at, created_at "
            "FROM scheduled_tasks WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        return {
            "user": dict(user) if user else None,
            "channels": [row["channel"] for row in channels],
            "facts": [dict(row) for row in facts],
            "instructions": [dict(row) for row in instructions],
            "messages": [dict(row) for row in messages],
            "fact_links": [dict(row) for row in fact_links],
            "scheduled_tasks": [dict(row) for row in scheduled_tasks],
        }

def add_scheduled_task(
    db_path: str, user_id: int, text: str, channel: str, key: str, local_date: str, local_time: str,
    due_at: str, max_active: int, days: str | None = None, until_date: str | None = None,
    times: int | None = None, every_minutes: int | None = None, window_start: str | None = None,
    window_end: str | None = None,
) -> tuple[int, int, bool] | None:
    """Store a reminder unless an active duplicate exists or the limit is reached."""
    with contextlib.closing(_connect(db_path)) as conn:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            active = conn.execute(
                "SELECT COUNT(*) FROM scheduled_tasks WHERE user_id=? AND state='active'", (user_id,)
            ).fetchone()[0]
            if every_minutes is None:
                duplicate = conn.execute(
                    "SELECT id FROM scheduled_tasks WHERE user_id=? AND state='active' AND kind='reminder' "
                    "AND text=? AND due_at=? AND days IS ? AND until_date IS ? AND times IS ? AND every_minutes IS NULL",
                    (user_id, text, due_at, days, until_date, times),
                ).fetchone()
            else:
                duplicate = conn.execute(
                    "SELECT id FROM scheduled_tasks WHERE user_id=? AND state='active' AND kind='reminder' "
                    "AND text=? AND days IS ? AND every_minutes=? AND window_start=? AND window_end=?",
                    (user_id, text, days, every_minutes, window_start, window_end),
                ).fetchone()
            if duplicate:
                conn.execute("COMMIT")
                return duplicate["id"], active, False
            if active >= max_active:
                conn.execute("COMMIT")
                return None
            cursor = conn.execute(
                "INSERT INTO scheduled_tasks (user_id, kind, text, channel, key, local_date, local_time, due_at, days, until_date, times, every_minutes, window_start, window_end) "
                "VALUES (?, 'reminder', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (user_id, text, channel, key, local_date, local_time, due_at, days, until_date, times, every_minutes, window_start, window_end),
            )
            task_id = cursor.lastrowid
            conn.execute("COMMIT")
            return task_id, active + 1, True
        except BaseException:
            conn.execute("ROLLBACK")
            raise

def get_active_tasks(db_path: str, user_id: int) -> list[dict]:
    """Return every active scheduled task owned by the user, in due order."""
    with contextlib.closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, text, local_date, local_time, due_at, days, until_date, times, occurrences, every_minutes, window_start, window_end "
            "FROM scheduled_tasks WHERE user_id=? AND state='active' ORDER BY due_at, id",
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]

def set_task_dues(db_path: str, user_id: int, dues: list[tuple[int, str, str, str]]) -> None:
    """Update active task due times and local positions only for the owning user."""
    with contextlib.closing(_connect(db_path)) as conn:
        with conn:
            conn.executemany(
                "UPDATE scheduled_tasks SET due_at=?, local_date=?, local_time=? WHERE id=? AND user_id=? AND state='active'",
                [(due_at, local_date, local_time, task_id, user_id) for task_id, due_at, local_date, local_time in dues],
            )

def claim_due_tasks(
    db_path: str, channel: str, now: str, stale_before: str, key: str | None = None,
    excluded: tuple[int, ...] = (),
) -> list[dict]:
    """Claim due reminders for one channel, never those in excluded, and return only claims this call won."""
    with contextlib.closing(_connect(db_path)) as conn:
        exclusion = f"AND t.id NOT IN ({', '.join('?' for _ in excluded)}) " if excluded else ""
        params = (channel, now, stale_before, *excluded, key, key)
        candidates = conn.execute(
            "SELECT t.id, t.user_id, t.text, t.channel, t.key, t.local_date, t.local_time, t.due_at, "
            "t.days, t.until_date, t.times, t.occurrences, t.every_minutes, t.window_start, t.window_end, u.timezone, u.language, "
            "EXISTS (SELECT 1 FROM user_channels c WHERE c.user_id=t.user_id "
            "AND c.channel=t.channel AND c.key=t.key) AS owned "
            "FROM scheduled_tasks t JOIN users u ON u.id=t.user_id "
            "WHERE t.state='active' AND t.kind='reminder' AND t.channel=? AND t.due_at<=? "
            "AND (t.claimed_at IS NULL OR t.claimed_at<?) " + exclusion + "AND u.deactivated_at IS NULL "
            "AND (? IS NULL OR t.key=?) ORDER BY t.due_at, t.id",
            params,
        ).fetchall()
        claimed = []
        for task in candidates:
            cursor = conn.execute(
                "UPDATE scheduled_tasks SET claimed_at=? WHERE id=? AND state='active' "
                "AND (claimed_at IS NULL OR claimed_at<?)",
                (now, task["id"], stale_before),
            )
            conn.commit()
            if cursor.rowcount == 1:
                claimed.append(dict(task))
        return claimed


def count_task_refusal(db_path: str, task_id: int, max_attempts: int, done_at: str) -> int | None:
    """Count a permanent send refusal and finish the task at its limit."""
    with contextlib.closing(_connect(db_path)) as conn:
        row = conn.execute(
            "UPDATE scheduled_tasks SET attempts=attempts+1, claimed_at=NULL, "
            "state=CASE WHEN attempts+1>=? THEN 'done' ELSE state END, "
            "done_at=CASE WHEN attempts+1>=? THEN ? ELSE done_at END "
            "WHERE id=? AND state='active' RETURNING attempts",
            (max_attempts, max_attempts, done_at, task_id),
        ).fetchone()
        conn.commit()
        return row["attempts"] if row else None

def _insert_task_message(conn, task_id: int, message: str) -> int | None:
    cursor = conn.execute(
        "INSERT INTO messages (user_id, role, content) "
        "SELECT user_id, 'assistant', ? FROM scheduled_tasks WHERE id=?",
        (message, task_id),
    )
    return cursor.lastrowid if cursor.rowcount == 1 else None


def finish_task(
    db_path: str, task_id: int, done_at: str, message: str | None = None, occurrences: int | None = None,
) -> tuple[bool, int | None]:
    """Mark an active task done and optionally save its assistant message."""
    with contextlib.closing(_connect(db_path)) as conn:
        cursor = conn.execute(
            "UPDATE scheduled_tasks SET state='done', done_at=?, claimed_at=NULL, "
            "occurrences=COALESCE(?, occurrences) WHERE id=? AND state='active' "
            "AND (? IS NULL OR occurrences<?)",
            (done_at, occurrences, task_id, occurrences, occurrences),
        )
        message_id = _insert_task_message(conn, task_id, message) if message is not None else None
        conn.commit()
        return cursor.rowcount == 1, message_id


def advance_task(
    db_path: str, task_id: int, occurrences: int, local_date: str, due_at: str, message: str,
    local_time: str | None = None,
) -> tuple[bool, int | None]:
    """Advance an active recurring task only forward and save its sent message atomically."""
    with contextlib.closing(_connect(db_path)) as conn:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = conn.execute(
                "UPDATE scheduled_tasks SET local_date=?, due_at=?, local_time=COALESCE(?, local_time), occurrences=?, attempts=0, claimed_at=NULL "
                "WHERE id=? AND state='active' AND occurrences<?",
                (local_date, due_at, local_time, occurrences, task_id, occurrences),
            )
            message_id = _insert_task_message(conn, task_id, message)
            conn.execute("COMMIT")
            return cursor.rowcount == 1, message_id
        except BaseException:
            conn.execute("ROLLBACK")
            raise

def release_task(db_path: str, task_id: int) -> None:
    """Clear a task's claim so a later delivery pass can try it again."""
    with contextlib.closing(_connect(db_path)) as conn:
        conn.execute("UPDATE scheduled_tasks SET claimed_at=NULL WHERE id=?", (task_id,))
        conn.commit()

def cancel_scheduled_task(db_path: str, user_id: int, task_id: int, done_at: str) -> bool:
    """Mark this user's active task done without deleting its row."""
    with contextlib.closing(_connect(db_path)) as conn:
        cursor = conn.execute(
            "UPDATE scheduled_tasks SET state='done', done_at=?, claimed_at=NULL "
            "WHERE id=? AND user_id=? AND state='active'",
            (done_at, task_id, user_id),
        )
        conn.commit()
        return cursor.rowcount == 1

def delete_tasks_done_before(db_path: str, cutoff: str) -> int:
    """Delete done scheduled tasks whose completion time is before the cutoff."""
    with contextlib.closing(_connect(db_path)) as conn:
        cursor = conn.execute(
            "DELETE FROM scheduled_tasks WHERE state='done' AND done_at < ?",
            (cutoff,),
        )
        conn.commit()
        return cursor.rowcount

def find_user_by_key(db_path, channel, key):
    with contextlib.closing(_connect(db_path)) as conn:
        row = conn.execute(
            """SELECT users.* FROM users
            JOIN user_channels ON user_channels.user_id = users.id
            WHERE user_channels.channel = ? AND user_channels.key = ?""",
            (channel, key)
        ).fetchone()
        return dict(row) if row else None
