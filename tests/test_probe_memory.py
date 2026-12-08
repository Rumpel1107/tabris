import hashlib
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import config
import pytest

from core.db import create_user, get_user, init_db

T0 = datetime(2026, 3, 10, 12, 0, 0)
TURNS = [f"I read chapter {i}" if i % 2 else f"leí el capítulo {i}" for i in range(16)]


def _at(**delta):
    return (T0 + timedelta(**delta)).strftime("%Y-%m-%d %H:%M:%S")


def _insert(db, table, **columns):
    marks = ",".join("?" * len(columns))
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({marks})", list(columns.values()))
        conn.commit()


def _msg(db, user, content, at, role="user", active=1):
    _insert(db, "messages", user_id=user, role=role, content=content, is_active=active, created_at=at)


def _fact(db, user, content, created, retired=None, active=1):
    _insert(db, "facts", user_id=user, content=content, is_active=active, retired_at=retired, created_at=created)


def _copy(tmp_path, count=16):
    db = str(tmp_path / "copy.db")
    init_db(db)
    user = create_user(db, "Alex", "es")
    for i in range(count):
        _msg(db, user, TURNS[i], _at(minutes=i))
    return db, user


def _main(db, user, tmp_path, *extra):
    from tools.probe_memory import main
    return main([db, str(user), "--report", str(tmp_path / "report.json"), *extra])


def test_the_facts_at_the_first_turn_are_rebuilt_from_the_dates_for_that_user_only(tmp_path):
    from tools.probe_memory import read_copy
    db, user = _copy(tmp_path, count=0)
    other = create_user(db, "Otra", "en")
    for who, content, at in ((user, "I read Dune", _at()), (user, "leí Dune", _at(hours=1)), (other, "I read Emma", _at())):
        _msg(db, who, content, at)
    _fact(db, user, "Retired later / Se retiró después", _at(days=-3), _at(hours=1), 0)
    _fact(db, user, "Retired at t0 / Retirado en t0", _at(days=-2), _at(), 0)
    _fact(db, user, "Active / Activo", _at(days=-1))
    _fact(db, user, "Retired before / Retirado antes", _at(days=-4), _at(days=-1), 0)
    _fact(db, user, "Created at t0 / Creado en t0", _at())
    _fact(db, user, "Inactive, undated / Inactivo sin fecha", _at(days=-5), None, 0)
    _fact(db, other, "Other's / De la otra", _at(days=-1))
    _, _, facts = read_copy(db, user, 15)
    assert [fact["content"] for fact in facts] == [
        "Retired later / Se retiró después", "Retired at t0 / Retirado en t0", "Active / Activo"]


@pytest.mark.parametrize("days, kept", [(15, 3), (5, 2), (10, 3)])
def test_days_bounds_the_window_from_the_last_turn_of_that_user(tmp_path, days, kept):
    from tools.probe_memory import read_copy
    db, user = _copy(tmp_path, count=0)
    contents = ["I read Dune", "leí Dune", "I finished it", "lo terminé"]
    for content, back in zip(contents, (20, 10, 1, 0)):
        _msg(db, user, content, _at(days=-back))
    _msg(db, create_user(db, "Otra", "en"), "I read Emma", _at(days=30))
    _, turns, _ = read_copy(db, user, days)
    assert [content for _, content in turns] == contents[-kept:]


def test_the_estimate_is_printed_with_the_briefs_lines_and_nothing_is_created(tmp_path, capsys):
    from core.memory_manager import distillation_prompt
    db, user = _copy(tmp_path)
    before = sorted(os.listdir(tmp_path))
    tokens_in = len(distillation_prompt(TURNS[:15], [], get_user(db, user), "es")) // 4
    cost = (tokens_in * 1.0 + 200 * 2.0) / 1_000_000
    with patch.multiple("config", MEMORY_TRIGGER_EXCHANGES=15, MEMORY_TRIGGER_SECONDS=1200):
        code = _main(db, user, tmp_path, "--models", "openai/gpt-6-luna=1/2", "deepseek:deepseek-chat")
    assert code == 0
    assert capsys.readouterr().out == (
        "turns 16, batches 1, pending 1\n"
        f"openai/gpt-6-luna: 1 calls, ~{tokens_in} tokens in, ~200 out, {cost:.4f} USD\n"
        f"deepseek:deepseek-chat: 1 calls, ~{tokens_in} tokens in, ~200 out, price not given\n")
    assert sorted(os.listdir(tmp_path)) == before


@pytest.mark.parametrize("link, shown", [
    ({"provider": "deepseek", "model": "deepseek-chat"}, "deepseek:deepseek-chat"),
    ({"provider": "openrouter", "model": "openai/gpt-6-luna"}, "openai/gpt-6-luna"),
])
def test_the_default_model_is_the_first_link_of_the_memory_roster(tmp_path, capsys, link, shown):
    db, user = _copy(tmp_path)
    with patch("config.MODELS", {**config.MODELS, "memory": [link]}):
        assert _main(db, user, tmp_path) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert lines[1].startswith(f"{shown}: 1 calls,")
    assert lines[1].endswith("price not given")


@pytest.mark.parametrize("kind", ["report-in-repo", "bad-model", "bad-price", "price-parts", "no-copy",
                                  "not-a-database", "unknown-user", "no-active-turn"])
def test_each_refusal_exits_2_before_anything_is_written(tmp_path, kind):
    from tools.probe_memory import main
    db, user = _copy(tmp_path)
    report, extra = tmp_path / "report.json", []
    if kind == "report-in-repo":
        report = Path(config.BASE_DIR) / "probe-report-test.json"
    elif kind in ("bad-model", "bad-price", "price-parts"):
        extra = ["--models", {"bad-model": "nosuch:model", "bad-price": "openai/gpt-6-luna=a/b",
                              "price-parts": "openai/gpt-6-luna=1/2/3"}[kind]]
    elif kind == "no-copy":
        db = str(tmp_path / "missing.db")
    elif kind == "not-a-database":
        db = str(tmp_path / "notes.txt")
        Path(db).write_text("lista de compras / shopping list")
    elif kind == "unknown-user":
        user = 999
    elif kind == "no-active-turn":
        user = create_user(db, "Sin turnos", "en")
        _msg(db, user, "I read Dune", _at(), active=0)
        _msg(db, user, "leí Dune", _at(), role="assistant")
    before = sorted(os.listdir(tmp_path))
    assert main([db, str(user), "--report", str(report), *extra]) == 2
    assert not report.exists()
    assert sorted(os.listdir(tmp_path)) == before


CHANGE = "HAS_CHANGES: yes\nNEW_FACTS:\n- {}\nRETIRE_IDS: 1"
ADD = "HAS_CHANGES: yes\nNEW_FACTS:\n- {}"
ONE, TWO = "acme/probe-one", "acme/probe-two"
LANGS = ("en", "es")


def _replay_copy(tmp_path, lang, count=3, gap=1300, start=None):
    folder = tmp_path / "data"
    folder.mkdir(exist_ok=True)
    db = str(folder / "copy.db")
    init_db(db)
    user = create_user(db, "Sam" if lang == "es" else "Alex", lang)
    for i in range(count):
        _msg(db, user, TURNS[i], _at(seconds=gap * i))
    if start:
        _fact(db, user, start, _at(days=-1))
    return db, user


def _go(db, user, tmp_path, answers, *models):
    seen, links = [], []

    def fake(client, provider, model, messages, temperature=0.7):
        seen.append((model, messages[0]["content"]))
        links.append((provider, model))
        answer = answers[model].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return 0.0, answer

    with patch.multiple("config", MEMORY_TRIGGER_EXCHANGES=15, MEMORY_TRIGGER_SECONDS=1200, MEMORY_MAX_NEW_FACTS=5), \
            patch("tools.probe_memory.call_model", fake, create=True), \
            patch("tools.probe_memory._client", create=True) as client:
        code = _main(db, user, tmp_path, "--run", "--models", *(models or (ONE,)))
    ids = [m.split(":", 1) if ":" in m.split("/")[0] else ["openrouter", m] for m in models or (ONE,)]
    if seen:
        assert {call.args[0] for call in client.call_args_list} == {provider for provider, _ in ids}
        assert set(links) <= {(provider, model) for provider, model in ids}
    return code, seen, client


def _line(model, errors="0 (-)", rejected=0, added=0, retired=0, start=0, end=0, median=0, batches=2):
    return (f"{model}: batches {batches}, errors {errors}, rejected {rejected}, added {added}, retired {retired}, "
            f"facts {start} -> {end}, median added {median} chars")


@pytest.mark.parametrize("lang, start, new", [("en", "lives in Lisbon", "lives in Porto"),
                                              ("es", "vive en Lisboa", "vive en Oporto")])
def test_each_model_replays_from_the_same_start_with_each_batchs_changes_applied_before_the_next(
        tmp_path, capsys, lang, start, new):
    db, user = _replay_copy(tmp_path, lang, start=start)
    answers = {ONE: [CHANGE.format(new), "HAS_CHANGES: no"], TWO: [CHANGE.format(new), "HAS_CHANGES: no"]}
    code, seen, _ = _go(db, user, tmp_path, answers, ONE, TWO)
    assert code == 0
    prompts = {model: [p for m, p in seen if m == model] for model in (ONE, TWO)}
    assert all(new in p[1] and start not in p[1] for p in prompts.values())
    assert start in prompts[TWO][0] and new not in prompts[TWO][0]
    out = capsys.readouterr().out.splitlines()
    for model in (ONE, TWO):
        assert _line(model, added=1, retired=1, start=1, end=1, median=len(new)) in out
    sections = (tmp_path / "report.json").read_text().split("## ")[1:]
    assert [s.splitlines()[0] for s in sections] == [ONE, TWO]
    for section in sections:
        assert f"- {_at()[:16]} → {_at(seconds=1300)[:16]}, 2 turns\n  + {new}\n  - {start}\n" in section
        tail = section.split("Active at the end:")[1]
        assert [row for row in tail.splitlines() if row.strip()] == [f"- {new}"]


@pytest.mark.parametrize("lang, fact", [("en", "drinks coffee without sugar"), ("es", "toma café sin azúcar")])
def test_wordings_go_to_the_owner_only_report_and_counts_to_the_terminal(tmp_path, capsys, lang, fact):
    db, user = _replay_copy(tmp_path, lang, count=2)
    report = tmp_path / "report.json"
    report.write_text("old")
    report.chmod(0o644)
    code, _, _ = _go(db, user, tmp_path, {ONE: [ADD.format(fact)]})
    out = capsys.readouterr().out
    assert code == 0 and report.stat().st_mode & 0o777 == 0o600
    assert fact in report.read_text() and fact not in out
    assert not any(TURNS[i] in text for i in range(2) for text in (out, report.read_text()))


@pytest.mark.parametrize("lang, start, new, more", [
    ("en", "lives in Lisbon", "lives in Porto", ("likes tea", "walks the dog every morning")),
    ("es", "vive en Lisboa", "vive en Oporto", ("toma té", "pasea al perro cada mañana"))])
def test_the_copy_is_never_written_and_a_direct_provider_id_is_split(tmp_path, capsys, lang, start, new, more):
    db, user = _replay_copy(tmp_path, lang, start=start)
    folder = Path(db).parent
    before = (hashlib.sha256(Path(db).read_bytes()).hexdigest(), sorted(os.listdir(folder)))
    two = "HAS_CHANGES: yes\nNEW_FACTS:\n" + "\n".join(f"- {fact}" for fact in more)
    code, seen, client = _go(db, user, tmp_path, {"any-model": [CHANGE.format(new), two]}, "deepseek:any-model")
    assert code == 0 and {model for model, _ in seen} == {"any-model"}
    client.assert_called_with("deepseek")
    assert _line("deepseek:any-model", added=3, retired=1, start=1, end=3, median=14) in capsys.readouterr().out.splitlines()
    assert (hashlib.sha256(Path(db).read_bytes()).hexdigest(), sorted(os.listdir(folder))) == before


@pytest.mark.parametrize("first, second, other, code, kinds", [
    (TimeoutError("Request timed out."), RuntimeError("Error code: 429 - rate limited"), None, 1, "2 (429, timeout)"),
    (TimeoutError("Request timed out."), "HAS_CHANGES: no", None, 0, "1 (timeout)"),
    (TimeoutError("Request timed out."), RuntimeError("Error code: 429 - rate limited"), "HAS_CHANGES: no", 0,
     "2 (429, timeout)")])
def test_the_exit_and_the_error_kinds_follow_which_calls_raised(tmp_path, capsys, first, second, other, code, kinds):
    db, user = _replay_copy(tmp_path, "en")
    answers = {ONE: [first, second], **({TWO: [other, other]} if other else {})}
    result, _, _ = _go(db, user, tmp_path, answers, *answers)
    assert result == code
    assert _line(ONE, errors=kinds) in capsys.readouterr().out.splitlines()
    assert "\n  +" not in (tmp_path / "report.json").read_text()


@pytest.mark.parametrize("lang, facts", [
    ("en", ["likes tea", "likes rain", "likes chess", "likes jazz", "likes maps", "likes figs"]),
    ("es", ["le gusta el té", "le gusta la lluvia", "le gusta el ajedrez", "le gusta el jazz",
            "le gustan los mapas", "le gustan los higos"])])
def test_an_answer_past_the_cap_is_counted_rejected_and_adds_nothing(tmp_path, capsys, lang, facts):
    db, user = _replay_copy(tmp_path, lang, count=2)
    answer = "HAS_CHANGES: yes\nNEW_FACTS:\n" + "\n".join(f"- {fact}" for fact in facts)
    code, _, _ = _go(db, user, tmp_path, {ONE: [answer]})
    assert code == 0
    assert _line(ONE, rejected=1, batches=1) in capsys.readouterr().out.splitlines()
    assert not any(fact in (tmp_path / "report.json").read_text() for fact in facts)


def test_a_copy_whose_turns_close_no_batch_is_refused_before_any_call(tmp_path, capsys):
    db, user = _replay_copy(tmp_path, "en", count=3, gap=60)
    code, seen, client = _go(db, user, tmp_path, {})
    assert code == 2 and not seen
    client.assert_not_called()
    assert len(capsys.readouterr().err.strip().splitlines()) == 1
    assert not (tmp_path / "report.json").exists()
