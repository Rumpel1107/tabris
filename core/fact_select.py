import logging
import math

import config
from core import embeddings
from core.db import get_fact_vectors, get_facts
from core.prompt import render_facts, strip_time_stamp
from core.recall import normalise, query_words

logger = logging.getLogger(__name__)


def words_ranking(query: str, facts: list[dict]) -> list[int]:
    """Rank matching facts by the rarity of their query words."""
    words = list(dict.fromkeys(
        word for word in query_words(query)
        if len(word) >= config.FACTS_WORD_MIN_CHARS
    ))
    if not words or not facts:
        return []

    contents = [normalise(fact["content"]) for fact in facts]
    document_counts = {
        word: sum(word in content for content in contents)
        for word in words
    }
    scores = {}
    for fact, content in zip(facts, contents):
        matching = [word for word in words if word in content]
        if matching:
            scores[fact["id"]] = sum(
                math.log(len(facts) / document_counts[word])
                for word in matching
            )
    return sorted(scores, key=lambda fact_id: (scores[fact_id], fact_id), reverse=True)


def meaning_ranking(query_vector: list[float], vectors: dict[int, list[float]]) -> list[int]:
    """Rank vectors by cosine similarity to the query vector."""
    query_norm = math.sqrt(sum(value * value for value in query_vector))
    scores = {}
    for fact_id, vector in vectors.items():
        vector_norm = math.sqrt(sum(value * value for value in vector))
        if query_norm == 0 or vector_norm == 0:
            scores[fact_id] = 0.0
        else:
            dot = sum(left * right for left, right in zip(query_vector, vector))
            scores[fact_id] = dot / (query_norm * vector_norm)
    return sorted(scores, key=lambda fact_id: (scores[fact_id], fact_id), reverse=True)


def turn_query(history: list[dict], user_input: str) -> str:
    """Join this message to the previous nonempty user message, if present."""
    previous = next(
        (strip_time_stamp(message["content"])
         for message in reversed(history)
         if message.get("role") == "user" and isinstance(message.get("content"), str)),
        "",
    )
    return f"{previous}\n{user_input}" if previous else user_input


def select_facts(db_path: str, user_id: int, facts: list[dict], language: str, query: str) -> list[dict]:
    """Choose this user's active facts for a bounded turn block and journal its size."""
    if not facts:
        return facts

    selection = facts
    whole_size = len(render_facts(facts, language))
    if whole_size > config.FACTS_TURN_MAX_CHARS:
        error = "empty" if not query.strip() else None
        if error is None:
            fact_ids = {fact["id"] for fact in facts}
            stored = get_fact_vectors(db_path, user_id, config.EMBED_MODEL)
            kept = {fact_id: stored[fact_id] for fact_id in fact_ids if fact_id in stored}
            lengths = {len(vector) for vector in kept.values()}
            if len(kept) != len(fact_ids) or len(lengths) != 1:
                error = "incomplete"
            else:
                vectors, error, _ = embeddings.post_embeddings(
                    config.EMBED_MODEL, [query], config.EMBED_TIMEOUT, config.OPENROUTER_PREFERENCES,
                )
                if error is None:
                    query_vector = vectors[0]
                    if len(query_vector) != next(iter(lengths)):
                        error = "incomplete"
                    else:
                        ranking = meaning_ranking(query_vector, kept)
        if error is not None:
            ranking = words_ranking(query, facts)
            logger.warning(
                f"facts: user {user_id} — meaning search failed ({error}), chosen by words and recency"
            )

        chosen = []
        chosen_ids = set()
        block_size = 0
        line_sizes = {
            fact["id"]: len(render_facts([fact], language))
            for fact in facts
        }

        def carry(fact: dict) -> bool:
            nonlocal block_size
            size = block_size + line_sizes[fact["id"]] + (1 if chosen else 0)
            if size > config.FACTS_TURN_MAX_CHARS:
                return False
            chosen.append(fact)
            chosen_ids.add(fact["id"])
            block_size = size
            return True

        recent_count = 0
        for fact in reversed(facts):
            if recent_count >= max(config.FACTS_TURN_RECENT, 0):
                break
            if carry(fact):
                recent_count += 1
        meaning_count = 0
        by_id = {fact["id"]: fact for fact in facts}
        for fact_id in ranking:
            if meaning_count >= max(config.FACTS_TURN_MEANING, 0):
                break
            if fact_id not in chosen_ids and carry(by_id[fact_id]):
                meaning_count += 1
        selection = [fact for fact in facts if fact["id"] in chosen_ids]

    size = len(render_facts(selection, language))
    suffix = (
        f", {whole_size} in all, past {config.FACTS_BLOCK_JOURNAL_CHARS}"
        if whole_size > config.FACTS_BLOCK_JOURNAL_CHARS else ""
    )
    logger.info(
        f"facts: user {user_id} — {len(selection)} of {len(facts)} carried, "
        f"the block is {size} characters{suffix}"
    )
    return selection


def forget_allowed(db_path: str, user_id: int, fact_id: int, turn_facts: list[dict] | tuple,
                   history: list[dict], language: str) -> bool:
    """Check whether this turn carried or previously showed an active fact."""
    if fact_id in {fact["id"] for fact in turn_facts}:
        return True
    fact = next((fact for fact in get_facts(db_path, user_id) if fact["id"] == fact_id), None)
    if fact is None:
        return False
    line = render_facts([fact], language)
    return any(
        message.get("role") == "assistant" and isinstance(message.get("content"), str)
        and line in message["content"].splitlines()
        for message in history
    )
