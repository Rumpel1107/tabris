import config
import logging
from collections.abc import Callable

from core import deadline

logger = logging.getLogger(__name__)

URL = "https://openrouter.ai/api/v1/decisions"
PREFERENCES = {"data_collection": "deny", "zdr": True}


def call(model: str, state: str, questions: dict[str, dict]) -> dict:
    """Ask one decision model typed questions about a text, and return the parsed body."""
    response = deadline.post(
        URL,
        headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"},
        json={"model": model, "state": state, "questions": questions, "provider": PREFERENCES},
        timeout=config.DECISION_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def ask[T](role: str, state: str, question: dict, read: Callable[[object], T | None]) -> T | None:
    """The first answer of a role's decision models that `read` can use, or None when none of them gave one."""
    for link in config.AGENT_ROLES[role]["providers"]:
        if link["provider"] != "decisions":
            continue
        try:
            reading = read(call(link["model"], state, {"decision": question})["answers"]["decision"])
        except Exception as error:
            # the kind and the status alone: an error's own text can carry what was sent
            status = getattr(getattr(error, "response", None), "status_code", "no status")
            logger.warning(f"{link['model']} gave no decision ({type(error).__name__}, {status}); trying next fallback...")
            continue
        if reading is not None:
            return reading
        logger.warning(f"{link['model']} gave no usable decision; trying next fallback...")
    return None


def probability(answer: object) -> float | None:
    """The probability of yes in a yes/no answer, or None when it holds none."""
    value = answer.get("noul") if isinstance(answer, dict) else None
    return value if type(value) in (int, float) and 0 <= value <= 1 else None
