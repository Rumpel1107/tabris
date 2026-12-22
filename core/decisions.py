import config
import logging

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
        timeout=config.PROVIDER_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def ask(role: str, state: str, question: dict) -> dict | None:
    """The first answer a role's decision models give, or None when it has none or none of them answered."""
    for link in config.AGENT_ROLES[role]["providers"]:
        if link["provider"] != "decisions":
            continue
        try:
            return call(link["model"], state, {"decision": question})["answers"]["decision"]
        except Exception as error:
            logger.warning(f"{link['model']} gave no decision ({type(error).__name__}: {error}); trying next fallback...")
    return None


def probability(answer: dict | None) -> float | None:
    """The probability of yes in a yes/no answer, or None when it holds none."""
    value = answer.get("noul") if isinstance(answer, dict) else None
    return value if type(value) in (int, float) and 0 <= value <= 1 else None
