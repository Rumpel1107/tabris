import importlib
import json
import os
import re
import statistics
import time
from pathlib import Path

import config
import httpx
import pytest
from hypothesis import given, strategies as st

from core.db import create_user, init_db, retire_fact, save_fact
from core.fact_select import meaning_ranking, words_ranking
from core.prompt import render_facts
from core.providers import PROVIDER_CONFIG
from tools.probe_fact_recall import fuse

pytestmark = pytest.mark.real_embeddings

BAD_CASES = "cases file is not a list of cases with a message and expected fact ids"
TEXTS = {
    "en": dict(toby="has a dog named Toby", toby_q="Toby is sick", then="and now?", veg="is vegetarian,\nno meat",
               veg_q="what could I cook tonight?", garden="grows beans in the garden {}", garden_q="garden",
               bike="rides a bicycle to work {}", bike_q="bicycle", filler="collects stamps {}"),
    "es": dict(toby="tiene un perro llamado Toby.", toby_q="Toby está enfermo", then="¿y ahora?", veg="es vegetariana,\nsin carne",
               veg_q="¿qué cocino esta noche?", garden="cultiva frijoles en el jardín {}", garden_q="jardín",
               bike="va en bicicleta al trabajo {}", bike_q="bicicleta", filler="colecciona sellos {}"),
}


def _run(capsys, *args):
    code = importlib.import_module("tools.probe_fact_recall").main([str(arg) for arg in args])
    out, err = capsys.readouterr()
    return code, out, err.strip()


def _lot(tmp_path, lang):
    t = TEXTS[lang]
    db = str(tmp_path / "copy.db")
    init_db(db)
    user, other, empty = (create_user(db, name, lang) for name in ("Alex", "Sam", "Kim"))
    contents = [t["toby"], t["veg"]] + [t["garden"].format(i) for i in range(18)] \
        + [t["bike"].format(i) for i in range(2)] + [t["filler"].format(i) for i in range(13)]
    ids = [save_fact(db, user, content) for content in contents]
    retired, foreign = save_fact(db, user, "retired fact"), save_fact(db, other, "foreign fact")
    retire_fact(db, user, retired, [])
    cases = [{"message": t["toby_q"], "expected": [ids[0]]}, {"message": t["veg_q"], "expected": [ids[1]]},
             {"message": t["bike_q"], "expected": [ids[20], ids[21]]}, {"message": t["garden_q"], "expected": [ids[2], ids[3]]}]
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases), encoding="utf-8")
    facts = [{"id": i, "content": c} for i, c in zip(ids, contents)]
    return dict(db=db, user=user, ids=ids, facts=facts, cases=cases, cases_path=cases_path, tmp=tmp_path,
                retired=retired, foreign=foreign, empty=empty)


def _size(selection):
    return len(render_facts(selection, "en")) if selection else 0


def _figures(lot):
    f = lot["facts"]
    selections = {10: [[f[0]], [], f[20:22], f[10:20]], 20: [[f[0]], [], f[20:22], f[2:20]], 30: [[f[0]], [], f[20:22], f[2:20]]}
    sizes = {k: [_size(s) for s in sel] for k, sel in selections.items()}
    lines = {k: f"block@{k} median {int(statistics.median(v))} max {max(v)}" for k, v in sizes.items()}
    first = f"facts 35, cases 4, block {len(render_facts(f, 'en'))} chars"
    second = f"words: recall@10 50%, recall@20 83%, recall@30 83%, {lines[30]}"
    return first, second, lines, sizes


CHECK_TEXT = "Probe sentence / frase de prueba"
MODEL = "baai/bge-m3"


def _ok(vectors):
    return httpx.Response(200, json={"data": [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vectors)], "usage": {}})


def _st(status, body=None):
    return httpx.Response(status) if body is None else httpx.Response(status, json=body)


def _embeds(vec):
    """Fake endpoint: the real preferences are honoured, an unknown provider is refused with 404."""
    return lambda body, n: _ok([vec(text) for text in body["input"]]) if body["provider"] == config.OPENROUTER_PREFERENCES else _st(404)


def _fake(monkeypatch, handler, waits=None):
    """Patch the deadline's post: record every call, answer by handler(body, call number), advance a clock by waits."""
    calls, clock = [], [0.0]

    def post(url, **kwargs):
        calls.append(dict(kwargs, url=url))
        if waits:
            clock[0] += waits[len(calls) - 1]
        answer = handler(kwargs["json"], len(calls))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr("core.deadline.post", post)
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "test-key")
    if waits:
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    return calls


def _go(capsys, lot, report, *extra):
    return _run(capsys, lot["db"], lot["user"], lot["cases_path"], "--report", report, "--run", *extra)


def _many(tmp_path, lang, count, queries):
    t, db = TEXTS[lang], str(tmp_path / "copy.db")
    init_db(db)
    user = create_user(db, "Alex", lang)
    contents = [t["garden"].format(i) for i in range(count)]
    ids = [save_fact(db, user, content) for content in contents]
    cases = [{"message": q, "expected": [ids[-1 - i]]} for i, q in enumerate(queries)]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    return dict(db=db, user=user, ids=ids, contents=contents, cases=cases, cases_path=path)


REFUSALS = [
    ("report_in_repo", lambda e: ({"report": Path(config.BASE_DIR) / "fact-probe-report.txt"}, "report path must be outside the repository")),
    ("report_dir_missing", lambda e: ({"report": e["tmp"] / "none" / "r.txt"}, "report path must be a file in an existing directory")),
    ("report_unwritable", lambda e: (e["tmp"].joinpath("ro").mkdir(mode=0o500) or {"report": e["tmp"] / "ro" / "r.txt"}, "report path is not writable")),
    ("report_is_copy", lambda e: ({"report": e["db"]}, "--report must not be the copy or the cases file")),
    ("report_is_cases_other_spelling", lambda e: (e["tmp"].joinpath("x").mkdir() or {"report": e["tmp"] / "x" / ".." / "cases.json"},
                                                  "--report must not be the copy or the cases file")),
    ("cases_in_repo", lambda e: ({"cases": Path(config.BASE_DIR) / "fact-probe-cases.json"}, "cases file must be outside the repository")),
    ("cases_missing", lambda e: ({"cases": e["tmp"] / "none.json"}, BAD_CASES)),
    ("cases_not_json", lambda e: ({"text": "not json"}, BAD_CASES)),
    ("cases_object", lambda e: ({"text": "{}"}, BAD_CASES)),
    ("cases_empty_list", lambda e: ({"text": "[]"}, BAD_CASES)),
    ("message_number", lambda e: ({"text": json.dumps([{"message": 3, "expected": [e["ids"][0]]}])}, BAD_CASES)),
    ("previous_number", lambda e: ({"text": json.dumps([{"message": "m", "previous": 5, "expected": [e["ids"][0]]}])}, BAD_CASES)),
    ("expected_empty", lambda e: ({"text": json.dumps([{"message": "m", "expected": []}])}, BAD_CASES)),
    ("expected_bool", lambda e: ({"text": json.dumps([{"message": "m", "expected": [True]}])}, BAD_CASES)),
    ("expected_twice", lambda e: ({"text": json.dumps([{"message": "m", "expected": [e["ids"][0]] * 2}])}, BAD_CASES)),
    ("expected_foreign", lambda e: ({"text": json.dumps([{"message": "m", "expected": [e["foreign"]]}])},
                                    f"case 1: fact {e['foreign']} is not an active fact of this user")),
    ("expected_retired", lambda e: ({"text": json.dumps([{"message": "m", "expected": [e["ids"][0]]}, {"message": "m", "expected": [e["retired"]]}])},
                                    f"case 2: fact {e['retired']} is not an active fact of this user")),
    ("shape_before_ids", lambda e: ({"text": json.dumps([{"message": "m", "expected": [999999]}, {"message": "m", "expected": []}])}, BAD_CASES)),
    ("copy_in_repo", lambda e: ({"copy": Path(config.BASE_DIR) / "fact-probe-copy.db"}, "database copy must be outside the repository")),
    ("copy_missing", lambda e: ({"copy": e["tmp"] / "none.db"}, "cannot read database copy (")),
    ("copy_not_database", lambda e: ({"copy": e["cases_path"]}, "cannot read database copy (")),
    ("user_unknown", lambda e: ({"user": 999999}, "user was not found in the database copy")),
    ("user_without_facts", lambda e: ({"user": e["empty"]}, "user has no active facts in the database copy")),
    ("run_without_report", lambda e: ({"extra": ["--run"]}, "--run needs --report, a path outside the repository")),
    *[(f"timeout_{name}", lambda e, v=v: ({"extra": ["--timeout", v]}, "--timeout must be above 0"))
      for name, v in (("zero", "0"), ("negative", "-1"), ("inf", "inf"), ("nan", "nan"))],
    ("model_with_prefix", lambda e: ({"extra": ["--models", "deepseek:any-model"]},
                                     "model ids are OpenRouter ids, without a provider prefix: deepseek:any-model")),
    ("key_empty", lambda e: ({"report": e["tmp"] / "r.txt", "extra": ["--run"], "key": ""}, "OPENROUTER_API_KEY is not set")),
    ("key_unset", lambda e: ({"report": e["tmp"] / "r.txt", "extra": ["--run"], "key": None}, "OPENROUTER_API_KEY is not set")),
]


@pytest.mark.parametrize("name,build", REFUSALS, ids=[name for name, _ in REFUSALS])
def test_each_refusal_exits_2_and_writes_nothing(name, build, tmp_path, capsys, monkeypatch):
    lot = _lot(tmp_path, "en")
    args, expected = build(lot)
    calls = _fake(monkeypatch, None)
    if "key" in args:
        monkeypatch.setattr(config, "OPENROUTER_API_KEY", args["key"])
    if "text" in args:
        lot["cases_path"].write_text(args["text"], encoding="utf-8")
    cases = args.get("cases", lot["cases_path"])
    report = args.get("report")
    watched = [Path(lot["db"]), Path(lot["cases_path"])]
    before = [p.read_bytes() for p in watched]
    existed = report is not None and Path(report).exists()
    argv = [args.get("copy", lot["db"]), args.get("user", lot["user"]), cases] + (["--report", report] if report else []) + args.get("extra", [])
    code, out, err = _run(capsys, *argv)
    assert not calls
    os.path.isdir(tmp_path / "ro") and os.chmod(tmp_path / "ro", 0o700)
    assert (code, out) == (2, "")
    assert err.startswith(expected) if expected.endswith("(") else err == expected
    assert [p.read_bytes() for p in watched] == before
    assert report is None or existed or not Path(report).exists()


@pytest.mark.parametrize("lang", ["en", "es"])
def test_words_recall_and_block_with_figures_only_on_the_terminal(lang, tmp_path, capsys, monkeypatch):
    lot = _lot(tmp_path, lang)
    first, second, _, sizes = _figures(lot)
    assert sum(sorted(sizes[30])[1:3]) % 2 == 1
    calls = _fake(monkeypatch, None)
    code, out, err = _run(capsys, lot["db"], lot["user"], lot["cases_path"])
    assert (code, err) == (0, "")
    tokens = (sum(len(f["content"]) for f in lot["facts"]) + sum(len(c["message"]) for c in lot["cases"])) // 4
    models = ("baai/bge-m3", "intfloat/multilingual-e5-large", "openai/text-embedding-3-small")
    assert out.splitlines() == [first, second] + [f"{m}: ~{tokens} tokens" for m in models]
    assert not calls
    assert not any(c["content"] in out + err for c in lot["facts"][:2]) and lot["cases"][0]["message"] not in out
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cases.json", "copy.db"]


@pytest.mark.parametrize("existing", [False, True])
def test_report_is_owner_only_and_carries_the_detail(existing, tmp_path, capsys):
    lot = _lot(tmp_path, "es")
    report = tmp_path / "report.txt"
    if existing:
        report.write_text("old", encoding="utf-8")
        report.chmod(0o644)
    first, second, lines, _ = _figures(lot)
    assert _run(capsys, lot["db"], lot["user"], lot["cases_path"], "--report", report)[0] == 0
    written = report.read_text(encoding="utf-8").splitlines()
    assert report.stat().st_mode & 0o777 == 0o600
    assert {first, second, *(f"words: {line}" for line in lines.values())} <= set(written)
    missed = [line for line in written if "missed" in line]
    assert missed == [f"words: case 2 missed [{lot['ids'][1]}] es vegetariana, sin carne"]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_previous_message_joins_the_query(lang, tmp_path, capsys):
    t = TEXTS[lang]
    db = str(tmp_path / "copy.db")
    init_db(db)
    user = create_user(db, "Alex", lang)
    contents = [t["toby"], "likes green tea" if lang == "en" else "le gusta el té verde",
                "works as a nurse" if lang == "en" else "trabaja como maestra"]
    ids = [save_fact(db, user, content) for content in contents]
    found = f"words: recall@10 100%, recall@20 100%, recall@30 100%, block@30 median {_size([{'id': ids[0], 'content': contents[0]}])} max {_size([{'id': ids[0], 'content': contents[0]}])}"
    lost = "words: recall@10 0%, recall@20 0%, recall@30 0%, block@30 median 0 max 0"
    for previous, expected in ((t["toby_q"], found), ("", lost)):
        cases = tmp_path / "cases.json"
        cases.write_text(json.dumps([{"previous": previous, "message": t["then"], "expected": [ids[0]]}]), encoding="utf-8")
        assert _run(capsys, db, user, cases)[1].splitlines()[1] == expected


@pytest.mark.parametrize("lang", ["en", "es"])
def test_only_the_users_active_facts_are_read(lang, tmp_path, capsys):
    word = {"en": "kayak", "es": "kayak"}[lang]
    db = str(tmp_path / "copy.db")
    init_db(db)
    user, other = create_user(db, "Alex", lang), create_user(db, "Sam", lang)
    active = [f"owns a red {word} number {i}" if lang == "en" else f"tiene un {word} rojo número {i}" for i in range(3)]
    ids = [save_fact(db, user, content) for content in active]
    retired = save_fact(db, user, f"retired {word} marker")
    save_fact(db, other, f"foreign {word} marker")
    retire_fact(db, user, retired, [])
    cases, report, copy_before = tmp_path / "cases.json", tmp_path / "report.txt", Path(db).read_bytes()
    cases.write_text(json.dumps([{"message": word, "expected": [ids[0]]}]), encoding="utf-8")
    code, out, err = _run(capsys, db, user, cases, "--report", report)
    size = _size([{"id": i, "content": c} for i, c in zip(ids, active)])
    assert out.splitlines()[0] == f"facts 3, cases 1, block {size} chars"
    assert out.splitlines()[1].endswith(f"block@30 median {size} max {size}")
    assert "retired " + word not in report.read_text(encoding="utf-8") + out
    assert "foreign " + word not in report.read_text(encoding="utf-8") + out
    assert Path(db).read_bytes() == copy_before


@given(st.lists(st.lists(st.integers(0, 9), unique=True, max_size=5), max_size=4))
def test_rule_fuse_is_the_union_and_keeps_a_unanimous_first(rankings):
    result = fuse(rankings)
    assert len(result) == len(set(result))
    assert set(result) == {item for ranking in rankings for item in ranking}
    firsts = {ranking[0] for ranking in rankings if ranking}
    if len(firsts) == 1:
        assert result[0] in firsts


@pytest.mark.parametrize("pinned, call_k, expected", [
    (60, None, [2, 9, 1, 8, 7]),
    (0, None, [9, 1, 2, 8, 7]),
    (60, 0, [9, 1, 2, 8, 7]),
])
def test_fuse_reads_k_at_the_call(monkeypatch, pinned, call_k, expected):
    monkeypatch.setattr(importlib.import_module("tools.probe_fact_recall"), "FACTS_FUSION_K", pinned)
    rankings = [[1, 8, 2], [9, 7, 2]]
    assert (fuse(rankings) if call_k is None else fuse(rankings, k=call_k)) == expected


def _qcases(cases):
    return [{"query": c["message"], "expected": c["expected"]} for c in cases]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_meaning_finds_what_words_miss_and_fusion_keeps_both(lang, tmp_path, capsys, monkeypatch):
    t, lot = TEXTS[lang], _lot(tmp_path, lang)
    facts, target = lot["facts"], lot["facts"][34]
    fifth = {"en": "quartz fjord", "es": "cuarzo fiordo"}[lang]
    assert not any(word in f["content"] for f in facts for word in fifth.split())
    cases = lot["cases"] + [{"message": fifth, "expected": [target["id"]]}]
    lot["cases_path"].write_text(json.dumps(cases), encoding="utf-8")
    special = {t["toby"]: [0, 1, 0], t["toby_q"]: [0, 1, 0], t["veg"]: [1, 0, 0], t["veg_q"]: [1, 0, 0], target["content"]: [0, 0, -1]}
    _fake(monkeypatch, _embeds(lambda text: special.get(text, [0, 0, 1])))
    report = tmp_path / "r.txt"
    code, out, err = _go(capsys, lot, report, "--models", MODEL)
    probe, qcases = importlib.import_module("tools.probe_fact_recall"), _qcases(cases)
    vectors = {f["id"]: special.get(f["content"], [0, 0, 1]) for f in facts}
    meaning = [meaning_ranking(special.get(c["message"], [0, 0, 1]), vectors) for c in cases]
    fused = [fuse([words_ranking(c["query"], facts), m]) for c, m in zip(qcases, meaning)]
    assert meaning[4].index(target["id"]) == 34 and fused[4].index(target["id"]) == 34
    assert meaning[0][0] == lot["ids"][0] and meaning[1][0] == lot["ids"][1]
    assert lot["ids"][0] in fused[0][:10] and lot["ids"][1] in fused[1][:10]
    own, own_lines = probe.figures(MODEL, meaning, qcases, facts)
    both, both_lines = probe.figures(f"fused {MODEL}", fused, qcases, facts)
    assert (code, err) == (0, "") and own.startswith(f"{MODEL}: recall@10 29%, recall@20 57%, recall@30 57%, block@30 median ")
    assert {own, both} <= set(out.splitlines())
    assert not any(f["content"] in out + err for f in facts) and not any(c["message"] in out + err for c in cases)
    written = report.read_text(encoding="utf-8").splitlines()
    missed = [f"fused {MODEL}: case {n} missed [{i}] {' '.join(next(f['content'] for f in facts if f['id'] == i).splitlines())}"
              for n, (ranking, c) in enumerate(zip(fused, qcases), start=1) for i in c["expected"] if i not in ranking[:30]]
    assert report.stat().st_mode & 0o777 == 0o600 and {*own_lines, *both_lines} <= set(written)
    assert [line for line in written if line.startswith(f"fused {MODEL}") and "missed" in line] == missed
    assert f"fused {MODEL}: case 5 missed [{target['id']}] {target['content']}" in missed


GOOD = _ok([[1.0, 0.0]])
CHECKS = [
    (_st(404), _st(404), "preferences refused (404)"),
    (_st(302), _st(404), "preferences refused (302)"),
    (_st(500), GOOD, "preferences refused (500)"),
    (httpx.ReadTimeout("slow"), _st(404), "preferences error (timeout)"),
    (_st(200, {}), _st(404), "preferences error (shape)"),
    (httpx.Response(200, content=b"not json"), _st(404), "preferences error (shape)"),
    (GOOD, GOOD, "preferences ignored"),
    (GOOD, _st(502), "preferences ignored"),
    (GOOD, httpx.ConnectError("down"), "preferences ignored"),
    (GOOD, _st(404), None),
]


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("first,second,line", CHECKS, ids=[str(i) for i in range(len(CHECKS))])
def test_real_text_leaves_only_for_an_honoured_model(first, second, line, lang, tmp_path, capsys, monkeypatch):
    lot, report = _lot(tmp_path, lang), tmp_path / "r.txt"
    base = _embeds(lambda text: [1.0, 0.0])

    def handler(body, n):
        if body["input"] == [CHECK_TEXT]:
            return first if body["provider"] == config.OPENROUTER_PREFERENCES else second
        return base(body, n)

    calls = _fake(monkeypatch, handler)
    code, out, err = _go(capsys, lot, report, "--models", MODEL)
    written = report.read_text(encoding="utf-8").splitlines()
    first_line, second_line, _, _ = _figures(lot)
    assert {first_line, second_line} <= set(written)
    if line is None:
        assert code == 0 and len(calls) > 2 and any(w.startswith(f"{MODEL}: honoured") for w in written)
        return
    assert code == 1 and all(c["json"]["input"] == [CHECK_TEXT] for c in calls)
    assert f"{MODEL}: {line}, skipped" in written
    assert f"{MODEL}: recall" not in out and not any(w.startswith("fused") for w in out.splitlines() + written) and not any(w.startswith(f"{MODEL}: honoured") for w in written)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_every_call_goes_through_the_deadline_with_the_preferences(lang, tmp_path, capsys, monkeypatch):
    t, models = TEXTS[lang], ["intfloat/multilingual-e5-large", MODEL]
    lot = _many(tmp_path, lang, 230, [t["garden_q"], t["toby_q"]])
    calls = _fake(monkeypatch, _embeds(lambda text: [1.0, float(len(text))]))
    assert _go(capsys, lot, tmp_path / "r.txt", "--models", *models, "--timeout", 7)[0] == 0
    url = PROVIDER_CONFIG["openrouter"]["base_url"] + "/embeddings"
    assert len(calls) == 14 and all(c["url"] == url and c["timeout"] == 7 for c in calls)
    assert all(c["headers"]["Authorization"] == "Bearer test-key" for c in calls)
    for k, model in enumerate(models):
        own = [c["json"] for c in calls[7 * k:7 * k + 7]]
        passage, query = ("passage: ", "query: ") if k == 0 else ("", "")
        assert [b["model"] for b in own] == [model] * 7
        assert [b["input"] for b in own[:2]] == [[CHECK_TEXT]] * 2
        assert [b["provider"] == config.OPENROUTER_PREFERENCES for b in own] == [True, False] + [True] * 5
        assert [len(b["input"]) for b in own[2:]] == [100, 100, 30, 1, 1]
        assert [x for b in own[2:5] for x in b["input"]] == [passage + c for c in lot["contents"]]
        assert [b["input"] for b in own[5:]] == [[query + c["message"]] for c in lot["cases"]]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_failed_or_ill_formed_call_degrades_and_is_counted(lang, tmp_path, capsys, monkeypatch):
    t = TEXTS[lang]
    lot = _many(tmp_path, lang, 150, [t["garden_q"], t["bike_q"], t["toby_q"], t["veg_q"], t["then"]])
    index = {c: i for i, c in enumerate(lot["contents"])}
    base = _embeds(lambda text: [1.0, index[text] / 100] if text in index else [0.0, 1.0])
    wrong_index = httpx.Response(200, json={"data": [{"object": "embedding", "index": 1, "embedding": [1.0, 0.0]}], "usage": {}})
    plan = {3: httpx.ReadTimeout("slow"), 5: _st(500), 6: _st(302), 7: httpx.Response(200, content=b"nope"), 8: wrong_index}
    waits = [9, 9, 1, 2, 0.5, 1, 1.5, 3, 4]
    _fake(monkeypatch, lambda body, n: plan[n] if n in plan else base(body, n), waits)
    report = tmp_path / "r.txt"
    code, out, err = _go(capsys, lot, report, "--models", MODEL)
    probe, facts, qcases = importlib.import_module("tools.probe_fact_recall"), [{"id": i, "content": c} for i, c in zip(lot["ids"], lot["contents"])], _qcases(lot["cases"])
    words = [words_ranking(c["query"], facts) for c in qcases]
    meaning = [[]] * 4 + [meaning_ranking([0.0, 1.0], {i: [1.0, k / 100] for k, i in enumerate(lot["ids"]) if k >= 100})]
    fused = [fuse([w, m]) for w, m in zip(words, meaning)]
    assert fused[:4] == words[:4] and all(i in lot["ids"][100:] for i in meaning[4])
    written = report.read_text(encoding="utf-8").splitlines()
    assert (code, err) == (0, "")
    assert (f"{MODEL}: honoured, errors 5 (302, 500, shape, timeout), wait query median 1.50s max 4.00s, wait batch max 2.00s") in written
    assert {probe.figures(MODEL, meaning, qcases, facts)[0], probe.figures(f"fused {MODEL}", fused, qcases, facts)[0]} <= set(out.splitlines())


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("case", ["batches_differ", "query_differs", "every_query_fails"])
def test_unequal_vectors_skip_the_model_and_failed_queries_keep_it_honoured(case, lang, tmp_path, capsys, monkeypatch):
    t = TEXTS[lang]
    lot = _many(tmp_path, lang, 150, [t["garden_q"], t["toby_q"]])

    def handler(body, n):
        if body["provider"] != config.OPENROUTER_PREFERENCES:
            return _st(404)
        if case == "every_query_fails" and n >= 5:
            return _st(500)
        size = 4 if (case == "batches_differ" and n == 4) or (case == "query_differs" and n == 6) else 3
        return _ok([[1.0] * size for _ in body["input"]])

    _fake(monkeypatch, handler)
    report = tmp_path / "r.txt"
    code, out, err = _go(capsys, lot, report, "--models", MODEL)
    written = report.read_text(encoding="utf-8").splitlines()
    assert code == 1 and err == ""
    if case == "every_query_fails":
        line = next(w for w in written if w.startswith(f"{MODEL}: honoured"))
        assert re.search(r"wait query median \d+\.\d\ds max \d+\.\d\ds", line)
        return
    assert f"{MODEL}: vectors of unequal length, skipped" in written
    assert f"{MODEL}: recall" not in out and "fused" not in out + "".join(written)
