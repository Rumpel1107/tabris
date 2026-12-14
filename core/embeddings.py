import logging
import math
import time

import config
import httpx
from core import deadline
from core.db import get_facts_without_vector, save_fact_vectors
from core.providers import PROVIDER_CONFIG

logger = logging.getLogger(__name__)
_FLOAT32_MAX = 3.4028234663852886e38


def error_kind(error: Exception) -> str:
    """Name an embedding request error without exposing its contents."""
    return "timeout" if isinstance(error, httpx.TimeoutException) else type(error).__name__


def parse_vectors(response: httpx.Response, count: int) -> list[list[float]]:
    """Validate and order one OpenRouter embeddings response."""
    data = response.json()["data"]
    if not isinstance(data, list) or len(data) != count:
        raise ValueError("shape")
    ordered = [None] * count
    for item in data:
        if not isinstance(item, dict) or item.get("object") != "embedding":
            raise ValueError("shape")
        index, vector = item.get("index"), item.get("embedding")
        if (not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < count
                or ordered[index] is not None or not isinstance(vector, list) or not vector):
            raise ValueError("shape")
        values = []
        for value in vector:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError("shape")
            try:
                number = float(value)
            except (OverflowError, ValueError):
                raise ValueError("shape") from None
            if not math.isfinite(number) or abs(number) > _FLOAT32_MAX:
                raise ValueError("shape")
            values.append(number)
        ordered[index] = values
    if any(vector is None for vector in ordered):
        raise ValueError("shape")
    return ordered


def post_embeddings(model: str, inputs: list[str], timeout: float, provider: dict) -> tuple[list[list[float]] | None, str | None, float]:
    """Make one embedding request and return vectors or its error kind."""
    try:
        before = time.monotonic()
        response = deadline.post(
            PROVIDER_CONFIG["openrouter"]["base_url"] + "/embeddings",
            headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"},
            json={"model": model, "input": inputs, "provider": provider}, timeout=timeout,
        )
        elapsed = time.monotonic() - before
    except Exception as error:
        elapsed = time.monotonic() - before
        return None, error_kind(error), elapsed
    if not 200 <= response.status_code < 300:
        return None, str(response.status_code), elapsed
    try:
        return parse_vectors(response, len(inputs)), None, elapsed
    except Exception:
        return None, "shape", elapsed


def fill_missing_vectors(db_path: str, user_id: int) -> int:
    """Fill batches until none is missing, at most EMBED_FILL_BATCHES."""
    written = 0
    for _ in range(config.EMBED_FILL_BATCHES):
        facts = get_facts_without_vector(db_path, user_id, config.EMBED_MODEL, config.EMBED_BATCH)
        if not facts:
            break
        vectors, error, _ = post_embeddings(
            config.EMBED_MODEL, [fact["content"] for fact in facts], config.EMBED_TIMEOUT,
            config.OPENROUTER_PREFERENCES,
        )
        if error is None and len({len(vector) for vector in vectors}) != 1:
            error = "shape"
        if error:
            logger.warning(f"embed: user {user_id} — {len(facts)} vector(s) not written ({error})")
            break
        count = save_fact_vectors(
            db_path, user_id, config.EMBED_MODEL,
            [(fact["id"], vector) for fact, vector in zip(facts, vectors)],
        )
        logger.info(f"embed: user {user_id} — {count} vector(s) written")
        written += count
        if count == 0:
            break
    return written
