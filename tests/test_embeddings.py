import importlib
import logging

import config
import httpx
import pytest
from hypothesis import given, strategies as st

from core import db as core_db
from core.db import create_user, deactivate_fact, init_db, save_fact

TEXTS = {"en": ["has a dog named Toby", "is vegetarian", "grows beans", "collects stamps"],
         "es": ["tiene un perro llamado Toby", "es vegetariano", "cultiva frijoles", "colecciona sellos"]}


def _embeddings():
    return importlib.import_module("core.embeddings")


def _item(index, vector, kind="embedding"):
    return {"object": kind, "index": index, "embedding": vector}


def _raw(*values):
    items = ",".join(f'{{"object":"embedding","index":{i},"embedding":[{v}]}}' for i, v in enumerate(values))
    return httpx.Response(200, content=('{"data":[' + items + ']}').encode())


GOOD = [_item(0, [1.0, 2.0]), _item(1, [3.0, 4.0])]


@pytest.mark.parametrize("response", [
    httpx.Response(200, json={"data": "x"}),
    httpx.Response(200, json={"data": GOOD[:1]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(1, [3.0], kind="other")]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(True, [3.0])]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(2, [3.0])]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(0, [3.0])]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(1, [])]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(1, ["1.0"])]}),
    httpx.Response(200, json={"data": [GOOD[0], _item(1, [True])]}),
    _raw("1.0", "NaN"),
    _raw("1.0", "Infinity"),
    _raw("1.0", "-Infinity"),
    _raw("1.0", "1e39"),
])
def test_parse_vectors_refuses_an_ill_formed_response(response):
    with pytest.raises(ValueError):
        _embeddings().parse_vectors(response, 2)


@given(vectors=st.lists(st.lists(st.floats(allow_nan=False, allow_infinity=False, width=32), min_size=1, max_size=4),
                        min_size=1, max_size=8), data=st.data())
def test_parse_vectors_returns_the_vectors_in_index_order(vectors, data):
    order = data.draw(st.permutations(range(len(vectors))))
    response = httpx.Response(200, json={"data": [_item(i, vectors[i]) for i in order]})

    assert _embeddings().parse_vectors(response, len(vectors)) == vectors


def _setup(tmp_path, monkeypatch, lang, batch, cap=10):
    for name, value in (("EMBED_BATCH", batch), ("EMBED_FILL_BATCHES", cap), ("EMBED_MODEL", "pinned/model"), ("EMBED_TIMEOUT", 7)):
        monkeypatch.setattr(config, name, value, raising=False)
    db_path = str(tmp_path / "test.db")
    init_db(db_path)
    a, b = create_user(db_path, "Ana", lang), create_user(db_path, "Lena", lang)
    return db_path, a, b, TEXTS[lang]


def _answer(inputs):
    return httpx.Response(200, json={"data": [_item(i, [float(i), 0.5]) for i, _ in enumerate(inputs)]})


@pytest.mark.real_embeddings
@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("cap, returns, batches", [(10, [3, 0], [[2, 1], [0]]), (1, [2, 1, 0], [[2, 1], [0]])])
def test_fill_missing_vectors_runs_batches_until_none_is_missing_within_its_cap(tmp_path, monkeypatch, lang, cap, returns, batches):
    db_path, a, b, texts = _setup(tmp_path, monkeypatch, lang, 2, cap)
    ids = [save_fact(db_path, a, text) for text in texts]
    deactivate_fact(db_path, a, ids[3])
    save_fact(db_path, b, "other " + texts[0])
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return _answer(kwargs["json"]["input"])

    monkeypatch.setattr("core.deadline.post", post)

    assert [_embeddings().fill_missing_vectors(db_path, a) for _ in returns] == returns

    assert [kw["json"]["input"] for _, kw in calls] == [[texts[i] for i in batch] for batch in batches]
    assert all(url.endswith("/embeddings") for url, _ in calls)
    assert all(kw["json"]["model"] == "pinned/model" and kw["timeout"] == 7 for _, kw in calls)
    assert all(kw["json"]["provider"] == config.OPENROUTER_PREFERENCES for _, kw in calls)
    assert set(core_db.get_fact_vectors(db_path, a, "pinned/model")) == set(ids[:3])


UNEQUAL = httpx.Response(200, json={"data": [_item(0, [1.0, 2.0]), _item(1, [1.0])]})
FAILURES = [
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.Response(500), "500"),
    (httpx.Response(413), "413"),
    (httpx.Response(200, json={"data": "x"}), "shape"),
    (_raw("1.0", "NaN"), "shape"),
    (UNEQUAL, "shape"),
]


@pytest.mark.real_embeddings
@pytest.mark.parametrize("failure, kind", FAILURES, ids=[kind for _, kind in FAILURES[:3]] + ["body", "nan", "unequal"])
def test_a_failed_fill_writes_nothing_logs_one_line_and_sends_the_same_facts_again(tmp_path, monkeypatch, caplog, failure, kind):
    db_path, a, _, texts = _setup(tmp_path, monkeypatch, "en", 2)
    [save_fact(db_path, a, text) for text in texts[:2]]
    sent, outcome = [], [failure]

    def post(url, **kwargs):
        sent.append(kwargs["json"]["input"])
        if isinstance(outcome[0], Exception):
            raise outcome[0]
        return outcome[0] if isinstance(outcome[0], httpx.Response) else _answer(kwargs["json"]["input"])

    monkeypatch.setattr("core.deadline.post", post)
    with caplog.at_level(logging.INFO):
        for _ in range(2):
            caplog.clear()
            assert _embeddings().fill_missing_vectors(db_path, a) == 0
            lines = [r for r in caplog.records if r.levelno == logging.WARNING]
            assert len(lines) == 1
            message = lines[0].getMessage()
            assert f"user {a}" in message and "2" in message and kind in message
            assert not any(text in caplog.text for text in texts)
            assert core_db.get_fact_vectors(db_path, a, "pinned/model") == {}
        outcome[0] = None
        assert _embeddings().fill_missing_vectors(db_path, a) == 2

    assert sent[0] == sent[1] == sent[2] and len(core_db.get_fact_vectors(db_path, a, "pinned/model")) == 2
