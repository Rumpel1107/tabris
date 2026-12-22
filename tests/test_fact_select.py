import importlib
import logging
import math
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from hypothesis import HealthCheck, assume, given, settings, strategies as st

import config
from core.db import create_user, deactivate_fact, get_facts, init_db, save_fact, save_fact_vectors
from core.prompt import render_facts
from core.recall import normalise, query_words
from tests.test_facts_block_size import _text

TEXT = st.text(alphabet="abcéÁ ", max_size=12)


def words_ranking(*args):
    return importlib.import_module("core.fact_select").words_ranking(*args)


def meaning_ranking(*args):
    return importlib.import_module("core.fact_select").meaning_ranking(*args)


def facts_of(*contents):
    return [{"id": number, "content": content} for number, content in enumerate(contents, start=1)]


@pytest.mark.parametrize("contents, query, empty_query", [
    (("walks every morning", "has a dog named Toby", "works as a nurse", "lives near the sea", "plays chess"),
     "TOBY is sick", "is ok"),
    (("camina cada mañana", "tiene un perro llamado Toby", "trabaja de enfermera", "vive junto al mar", "juega ajedrez"),
     "Tobý está enfermo", "y yo"),
])
def test_query_words_select_the_fact_case_and_accent_free(contents, query, empty_query):
    facts = facts_of(*contents)
    assert words_ranking(query, facts)[0] == 2
    assert words_ranking(empty_query, facts) == []


@pytest.mark.parametrize("contents, query, every_query", [
    (("likes tea", "likes jazz", "likes rain", "likes hills", "owns a bike", "reads at night"),
     "likes jazz", "likes"),
    (("le gusta el té", "le gusta el jazz", "le gusta la lluvia", "le gusta el monte", "tiene bici", "lee de noche"),
     "gusta jazz", "gusta"),
])
def test_rarer_word_outranks_common_one(contents, query, every_query):
    assert words_ranking(query, facts_of(*contents)) == [2, 4, 3, 1]
    assert words_ranking(every_query, facts_of(*contents[:4])) == [4, 3, 2, 1]


@given(st.lists(TEXT, max_size=6), TEXT)
def test_rule_words_ranking_holds_each_matching_fact_once(contents, query):
    facts = facts_of(*contents)
    words = [word for word in query_words(query) if len(word) >= 3]
    expected = {fact["id"] for fact in facts if any(word in normalise(fact["content"]) for word in words)}
    ranking = words_ranking(query, facts)
    assert len(ranking) == len(set(ranking))
    assert set(ranking) == expected


@pytest.mark.parametrize("contents, query", [
    (("walks daily", "owns a cat", "plays chess", "reads at night"), "cat"),
    (("camina a diario", "toma el sol", "juega ajedrez", "lee de noche"), "sol"),
])
def test_three_letter_word_alone_selects_its_fact(contents, query):
    assert words_ranking(query, facts_of(*contents)) == [2]


@pytest.mark.parametrize("contents, query", [
    (("has a zebra", "red kite", "blue boat", "blue door", "red barn", "red blue flag", "red cup", "blue hat"),
     "zebra red blue"),
    (("tiene una cebra", "cometa rojo", "barco azul", "puerta azul", "granero rojo", "banco rojo y azul",
      "gorro rojo", "sombrero azul"), "cebra rojo azul"),
])
def test_one_rare_word_outranks_two_common_words(contents, query):
    assert words_ranking(query, facts_of(*contents))[:2] == [1, 6]


def test_meaning_ranking_orders_by_cosine_ties_by_id_descending():
    vectors = {1: [1, 0], 2: [0.6, 0.8], 3: [0, 1], 4: [0, 0]}
    assert meaning_ranking([1, 0], vectors) == [1, 2, 4, 3]
    assert meaning_ranking([0, 0], vectors) == [4, 3, 2, 1]


ANSWER = ([[1, 0]], None, 0.1)
TOPIC = {"en": "likes the hills around town", "es": "le gustan los cerros del pueblo"}
LANGS = pytest.mark.parametrize("lang", ["en", "es"])


def topic(lang, number):
    return f"{TOPIC[lang]} {number}"


def world(tmp_path, lang, contents, vectors, name="Lena"):
    """A user with the facts saved and the vectors of those indexed in vectors, as (db_path, user_id, ids)."""
    db_path = str(tmp_path / "select.db")
    init_db(db_path)
    user_id = create_user(db_path, name, lang)
    ids = [save_fact(db_path, user_id, content) for content in contents]
    save_fact_vectors(db_path, user_id, config.EMBED_MODEL, [(ids[index], vector) for index, vector in vectors.items()])
    return db_path, user_id, ids


def select(where, lang, query="what", answer=ANSWER, bound=None, **pins):
    """Run select_facts on the user's active facts and return the chosen facts, the patched call and the bound."""
    db_path, user_id, _ = where
    facts = get_facts(db_path, user_id)
    limit = bound(facts) if bound else len(render_facts(facts, lang)) - 1
    pins = {"FACTS_TURN_RECENT": 0, **pins, "FACTS_TURN_MAX_CHARS": limit}
    with ExitStack() as stack:
        for name, value in pins.items():
            stack.enter_context(patch.object(config, name, value, create=True))
        call = stack.enter_context(patch("core.embeddings.post_embeddings", return_value=answer))
        chosen = importlib.import_module("core.fact_select").select_facts(db_path, user_id, facts, lang, query)
    return chosen, call, limit


def ids_of(facts):
    return [fact["id"] for fact in facts]


@LANGS
@pytest.mark.parametrize("long_last, vectors, recent, expected", [
    (False, [[1, 0], [0.9, 0.1], [0.5, 0.5], [0.1, 0.9], [0, 1], [0, 1]], 2, [0, 1, 4, 5]),
    (True, [[1, 0], [0, 1], [0, 1]], 1, [0, 1]),
])
def test_recent_first_then_meaning_in_creation_order_within_the_bound(tmp_path, lang, long_last, vectors, recent, expected):
    contents = [topic(lang, number) for number in range(1, len(vectors) + 1)]
    contents[-1] *= 3 if long_last else 1
    where = world(tmp_path, lang, contents, dict(enumerate(vectors)))
    chosen, _, limit = select(where, lang, FACTS_TURN_RECENT=recent,
                              bound=lambda facts: len(render_facts([facts[index] for index in expected], lang)))
    assert ids_of(chosen) == [where[2][index] for index in expected]
    assert len(render_facts(chosen, lang)) <= limit


@LANGS
@pytest.mark.parametrize("delta, expected", [(0, [1, 2]), (1, [2, 3])])
def test_a_fact_past_the_bound_is_passed_over_and_one_on_it_is_carried(tmp_path, lang, delta, expected):
    contents = [topic(lang, number) for number in range(1, 5)]
    contents[1] += "x" * delta
    where = world(tmp_path, lang, contents, dict(enumerate([[0, 1], [0.9, 0.1], [1, 0], [0.5, 0.5]])))
    chosen, _, limit = select(where, lang, bound=lambda facts: len(render_facts(facts[2:], lang)))
    assert ids_of(chosen) == [where[2][index] for index in expected]
    assert len(render_facts(chosen, lang)) == limit


@LANGS
@pytest.mark.parametrize("delta, calls", [(0, 0), (-1, 1)])
def test_a_block_that_fits_carries_every_fact_without_a_call(tmp_path, lang, delta, calls):
    where = world(tmp_path, lang, [topic(lang, number) for number in (1, 2, 3)], {0: [1, 0], 1: [0, 1], 2: [0, 1]})
    chosen, call, _ = select(where, lang, FACTS_TURN_RECENT=1,
                             bound=lambda facts: len(render_facts(facts, lang)) + delta)
    assert call.call_count == calls
    assert delta or ids_of(chosen) == where[2]


DOG = {"en": "has a dog named Toby", "es": "tiene un perro llamado Toby"}
SICK = {"en": "Toby is sick", "es": "Toby está enfermo"}
THREE = {1: [1, 0], 2: [1, 0], 3: [1, 0]}


@LANGS
@pytest.mark.parametrize("case, vectors, answer, calls", [
    ("one_missing", THREE, ANSWER, 0),
    ("model_switch", {}, ANSWER, 0),
    ("lengths_differ", {0: [0, 1], 1: [0.9, 0.1, 0], 2: [0.9, 0.1, 0], 3: [0.9, 0.1, 0]}, ANSWER, 0),
    ("query_length_differs", {0: [0, 1], 1: [1, 0], 2: [1, 0], 3: [1, 0]}, ([[1, 0, 0]], None, 0.1), 1),
])
def test_meaning_ranks_only_over_complete_vectors_otherwise_words_name_incomplete(tmp_path, caplog, lang, case, vectors, answer, calls):
    contents = [DOG[lang]] + [topic(lang, number) for number in range(1, 4)]
    where = world(tmp_path, lang, contents, vectors)
    if case == "model_switch":
        save_fact_vectors(where[0], where[1], "other/model", [(fact_id, [1, 0]) for fact_id in where[2]])
    caplog.set_level(logging.INFO)
    chosen, call, _ = select(where, lang, query=SICK[lang], answer=answer, FACTS_TURN_RECENT=1)
    said = [r.getMessage() for r in caplog.records if r.name == "core.fact_select" and r.levelno == logging.WARNING]
    assert ids_of(chosen) == [where[2][0], where[2][3]]
    assert call.call_count == calls
    assert said == [f"facts: user {where[1]} — meaning search failed (incomplete), chosen by words and recency"]
    assert not any(content in r.getMessage() for content in contents for r in caplog.records)
SICK_AGAIN = {"en": "Toby is sick again ", "es": "Toby está enfermo otra vez "}
SLEEPS = {"en": "Toby sleeps", "es": "Toby duerme"}


@LANGS
@pytest.mark.parametrize("kind", ["timeout", "503", "shape", "empty"])
def test_a_failed_meaning_search_chooses_by_words_and_recency_and_names_only_its_kind(tmp_path, caplog, lang, kind):
    contents = [DOG[lang]] + [topic(lang, number) for number in range(1, 4)]
    where = world(tmp_path, lang, contents, {index: [1, 0] for index in range(4)})
    caplog.set_level(logging.INFO)
    chosen, call, _ = select(where, lang, query="" if kind == "empty" else SICK[lang], answer=(None, kind, 0.1),
                             FACTS_TURN_RECENT=1)
    said = [r.getMessage() for r in caplog.records if r.name == "core.fact_select" and r.levelno == logging.WARNING]
    assert ids_of(chosen) == [where[2][index] for index in ([3] if kind == "empty" else [0, 3])]
    assert call.call_count == (kind != "empty")
    assert said == [f"facts: user {where[1]} — meaning search failed ({kind}), chosen by words and recency"]
    assert not any(content in r.getMessage() for content in contents for r in caplog.records)


@LANGS
@pytest.mark.parametrize("kept, expected", [([1, 3], [1, 3]), (None, [0, 1, 3])])
def test_words_fallback_fills_in_rank_order_and_passes_over_a_fact_past_the_bound(tmp_path, lang, kept, expected):
    contents = [SICK_AGAIN[lang] * 3, SLEEPS[lang], topic(lang, 2), topic(lang, 3)]
    where = world(tmp_path, lang, contents, {index: [1, 0] for index in range(4)})
    bound = (lambda facts: len(render_facts([facts[index] for index in kept], lang))) if kept else None
    chosen, _, limit = select(where, lang, query=SICK[lang], answer=(None, "timeout", 4.0), bound=bound,
                              FACTS_TURN_RECENT=1)
    assert ids_of(chosen) == [where[2][index] for index in expected]
    assert len(render_facts(chosen, lang)) <= limit


GARDEN = {"en": "on the garden project prefers short replies and plain words ",
          "es": "en el proyecto del huerto prefiere respuestas cortas y palabras simples "}
GARDEN_QUERY = {"en": "garden project", "es": "proyecto huerto"}


@LANGS
@pytest.mark.parametrize("source, answer", [("meaning", ([[1, 0]], None, 0.1)), ("words", (None, "timeout", 4.0))])
def test_a_turn_fills_the_block_with_every_ranked_fact_that_fits(tmp_path, caplog, lang, source, answer):
    on_topic = [(f"{number} " + GARDEN[lang] * 3)[:150] for number in range(17)]
    others = [_text(lang, 60, number) for number in range(120)]
    vectors = {index: [1, 0] if index < 17 else [0, 1] for index in range(137)}
    where = world(tmp_path, lang, on_topic + others, vectors)
    ids = where[2]
    assert 8000 < len(render_facts(get_facts(where[0], where[1]), lang)) < 12000
    caplog.set_level(logging.INFO)
    chosen, _, _ = select(where, lang, query=GARDEN_QUERY[lang], answer=answer, FACTS_TURN_RECENT=5,
                          bound=lambda facts: 8000)
    size = len(render_facts(chosen, lang))
    said = [r.getMessage() for r in caplog.records if r.name == "core.fact_select" and r.levelno == logging.INFO]
    assert size <= 8000
    assert said == [f"facts: user {where[1]} — {len(chosen)} of 137 carried, the block is {size} characters"]
    if source == "meaning":
        assert set(ids[:17] + ids[-5:]) <= set(ids_of(chosen))
        left = [fact for fact in get_facts(where[0], where[1]) if fact["id"] not in ids_of(chosen)]
        assert left and all(size + 1 + len(render_facts([fact], lang)) > 8000 for fact in left)
    else:
        warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert ids_of(chosen) == ids[:17] + ids[-5:]
        assert warned == [f"facts: user {where[1]} — meaning search failed (timeout), chosen by words and recency"]
    assert "FACTS_TURN_MEANING" not in vars(config)


@LANGS
def test_another_users_facts_and_vectors_never_enter(tmp_path, lang):
    mine = world(tmp_path, lang, [topic(lang, number) for number in (1, 2, 3)], {0: [0, 1], 1: [0, 1], 2: [0, 1]})
    world(tmp_path, lang, [topic(lang, number) for number in (4, 5)], {0: [1, 0], 1: [1, 0]}, name="Mara")
    module = importlib.import_module("core.fact_select")
    compared, real = [], module.meaning_ranking
    with patch.object(module, "meaning_ranking", side_effect=lambda query, vectors: compared.append(set(vectors)) or real(query, vectors)):
        chosen, _, _ = select(mine, lang, FACTS_TURN_RECENT=1)
    assert set(ids_of(chosen)) <= set(mine[2])
    assert compared and all(ids <= set(mine[2]) for ids in compared)


@LANGS
def test_a_retired_fact_is_never_carried_whatever_its_vector(tmp_path, lang):
    where = world(tmp_path, lang, [topic(lang, number) for number in (1, 2, 3)], {0: [0, 1], 1: [1, 0], 2: [0, 1]})
    deactivate_fact(where[0], where[1], where[2][1])
    chosen, _, _ = select(where, lang)
    assert where[2][1] not in ids_of(chosen)


@pytest.mark.parametrize("history, message, expected", [
    ([{"role": "system", "content": "s"}, {"role": "user", "content": "[2026-12-14 09:00] Toby is sick"},
      {"role": "assistant", "content": "I am sorry"}], "and tomorrow?", "Toby is sick\nand tomorrow?"),
    ([{"role": "system", "content": "s"}, {"role": "user", "content": "[2026-12-14 09:00] Toby está enfermo"},
      {"role": "assistant", "content": "Lo siento"}], "¿y mañana?", "Toby está enfermo\n¿y mañana?"),
    ([{"role": "system", "content": "s"}], "and tomorrow?", "and tomorrow?"),
    ([{"role": "system", "content": "s"}, {"role": "user", "content": "[2026-12-14 09:00] "}], "¿y mañana?", "¿y mañana?"),
    ([{"role": "system", "content": "s"}, {"role": "user", "content": ""}], "and tomorrow?", "and tomorrow?"),
])
def test_turn_query_joins_the_previous_user_message_without_its_stamp(history, message, expected):
    assert importlib.import_module("core.fact_select").turn_query(history, message) == expected


def _cosine(left, right):
    return sum(a * b for a, b in zip(left, right)) / (math.hypot(*left) * math.hypot(*right))


VECTOR = st.lists(st.integers(-9, 9), min_size=2, max_size=2).filter(any)


@settings(suppress_health_check=[HealthCheck.filter_too_much])
@given(VECTOR, st.lists(VECTOR, min_size=2, max_size=3), st.integers(2, 9), st.integers(0, 2))
def test_guard_rule_a_vectors_length_never_changes_the_ranking(query, stored, factor, picked):
    scores = [_cosine(query, vector) for vector in stored]
    assume(all(abs(score - other) > 1e-6 for index, score in enumerate(scores) for other in scores[:index]))
    vectors = dict(enumerate(stored, start=1))
    scaled = {**vectors, picked % len(stored) + 1: [value * factor for value in vectors[picked % len(stored) + 1]]}
    assert meaning_ranking(query, scaled) == meaning_ranking(query, vectors)


def test_guard_cosine_not_a_dot_product_example():
    assert meaning_ranking([1, 0], {1: [10, 10], 2: [1, 0.1]}) == [2, 1]
