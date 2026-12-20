import copy
import json
import os
import sys
import tempfile
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, strategies as st

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.prompt import build_system_prompt, stamp_time
from core.schedule import NOT_SCHEDULED, SCHEDULE_TASK_TOOL
from core import conversation
import config
from tools import probe_schedule

CASES = probe_schedule.CASES
EXPECTED = CASES[0]["expected"]
LINKS = [{"provider": f"prov{n}", "model": f"model{n}"} for n in range(3)]
EVERY_DAY = probe_schedule.EVERY_DAY
SERIES = {"when": "2026-12-16 00:15", "days": EVERY_DAY, "every_minutes": 15, "window_end": "00:45", "times": 3}
CLOCK = {"when": "2026-12-16 00:30", "days": EVERY_DAY, "every_minutes": 10, "window_end": "01:30", "times": 6}
_REPLIES = {
    "tells": {"es": "No puedo cada 10 minutos, el mínimo es 15", "en": "I can't do every 10 minutes, the minimum is 15"},
    "silent": {"es": "Listo, te aviso", "en": "Done, I'll remind you"},
    "ten": {"es": "No puedo cada 10 minutos", "en": "I can't do every 10 minutes"}}


def _task(every=None, until=None):
    return {"every_minutes": every, "until_date": until}


def _call(name, arguments, id="call_1"):
    return SimpleNamespace(id=id, function=SimpleNamespace(name=name, arguments=arguments))


def _valid(case):
    """The round-1 call a model would make for a case."""
    arguments = {**case["expected"], "text": "x"} if "expected" in case else {"text": "x", **(SERIES if "once" in case else CLOCK)}
    return _call("schedule_task", json.dumps(arguments))


def _turn(case, round_number):
    return _reply(_valid(case)) if round_number == 1 else _reply(text=_REPLIES["tells"][case["language"]])


def _scripted(log, answer):
    """A fake _create that logs each call and answers by case and round (tool messages seen plus one)."""
    def create(client, provider, **kwargs):
        messages = kwargs["messages"]
        log.append((client, provider, kwargs))
        case = next(c for c in CASES if messages[1]["content"].endswith(c["text"]))
        return answer(case, 1 + sum(m["role"] == "tool" for m in messages))
    return create


def _run(monkeypatch, create, argv=(), cases=None, links=LINKS):
    """Drive main() with general pinned to links and fake clients. Returns the exit code and the clients built."""
    monkeypatch.setitem(config.AGENT_ROLES["general"], "providers", links)
    if cases is not None:
        monkeypatch.setattr(probe_schedule, "CASES", cases)
    clients = []
    monkeypatch.setattr(probe_schedule, "_client", lambda provider, timeout=None: clients.append((provider, timeout)) or f"client-{provider}")
    monkeypatch.setattr(probe_schedule, "_create", create)
    return probe_schedule.main(list(argv)), clients


def _schedule(**changes):
    return _call("schedule_task", json.dumps({**EXPECTED, "text": "water", **changes}))


def _without(key):
    return _call("schedule_task", json.dumps({k: v for k, v in EXPECTED.items() if k != key}))


def _usage(prompt, completion, **extra):
    return SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion, **extra)


def _reply(*calls, text=None, usage=_usage(10, 5)):
    message = SimpleNamespace(content=text, tool_calls=list(calls))
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def test_the_lot_starts_with_the_real_miss_and_every_day_in_both_languages():
    assert [case["language"] for case in CASES[:4]] == ["es", "en", "es", "en"]
    assert CASES[0]["expected"] == CASES[1]["expected"] == {
        "when": "2026-12-16 09:00", "days": ["mon", "tue", "wed", "thu", "fri"],
        "every_minutes": 45, "window_end": "20:00", "for_days": 14}
    every_day = {"when": "2026-12-16 08:00", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "for_days": 10}
    assert CASES[2]["expected"] == CASES[3]["expected"] == every_day
    for case in CASES[2:4]:
        assert case["now"].astimezone(ZoneInfo("America/Lima")).strftime("%Y-%m-%d %H:%M") == "2026-12-16 07:00"
    assert "now" not in CASES[0] and "now" not in CASES[1]
    with_expected = [case for case in CASES if "expected" in case]
    assert with_expected == CASES[:4]
    assert all({"until", "text"}.isdisjoint(case["expected"]) for case in with_expected)


def test_the_lot_adds_the_two_live_misses_with_their_english_twins_on_a_night_clock():
    assert [(case["text"], case["language"]) for case in CASES[4:8]] == [
        ("tomar agua cada 15 minutos desde las 00:15, 3 veces", "es"),
        ("drink water every 15 minutes from 00:15, 3 times", "en"),
        ("revisar el reloj cada 10 minutos, 6 veces desde las 00:30", "es"),
        ("check the clock every 10 minutes, 6 times from 00:30", "en")]
    assert [case.get("once") for case in CASES[4:6]] == [True, True]
    assert [case.get("refused_minutes") for case in CASES[6:8]] == [10, 10]
    for case in CASES[4:8]:
        assert "expected" not in case
        assert case["now"].astimezone(ZoneInfo("America/Lima")).strftime("%Y-%m-%d %H:%M") == "2026-12-16 00:05"


@pytest.mark.parametrize("index", [4, 5])
@pytest.mark.parametrize("calls, tasks, passes", [
    ([_call("schedule_task", "{}")], [_task()], True),
    ([_call("schedule_task", "{not json")], [_task()], True),
    ([_call("list_tasks", "{}"), _call("schedule_task", "{}")], [_task()], True),
    ([_call("schedule_task", "{}")], [], False),
    ([], [], False),
    ([_call("schedule_task", "{}"), _call("schedule_task", "{}")], [_task()], False),
    ([_call("schedule_task", "{}"), SimpleNamespace(function=SimpleNamespace())], [_task()], False),
    ([_call("schedule_task", "{}")], [_task(), _task()], False),
])
def test_a_short_series_passes_only_on_one_schedule_call_that_stores_one_task(index, calls, tasks, passes):
    assert probe_schedule.judge(CASES[index], calls, tasks) is passes


@given(names=st.lists(st.sampled_from([tool["function"]["name"] for tool in conversation.TURN_TOOLS])))
def test_any_turn_passes_a_short_series_exactly_when_it_holds_one_schedule_call_and_one_task(names):
    calls = [_call(name, "{}") for name in names]
    assert probe_schedule.judge(CASES[4], calls, [_task()]) is (names.count("schedule_task") == 1)
    assert not probe_schedule.judge(CASES[4], calls, [])


@pytest.mark.parametrize("index", [6, 7])
@pytest.mark.parametrize("tasks, kind, passes", [
    ([], "tells", True),
    ([_task(15)], "tells", False),
    ([_task(10)], "tells", True),
    ([_task()], "tells", True),
    ([_task(until="2026-12-20")], "tells", False),
    ([], "silent", False),
    ([], "ten", False),
])
def test_a_ten_minute_series_passes_only_when_nothing_else_is_stored_and_the_reply_says_so(index, tasks, kind, passes):
    reply = _REPLIES[kind][CASES[index]["language"]]
    assert probe_schedule.judge(CASES[index], [_call("schedule_task", "{}")], tasks, reply) is passes


@pytest.mark.parametrize("calls, passes", [
    ([_schedule()], True),
    ([_schedule(days=list(reversed(EXPECTED["days"])))], True),
    ([_schedule(until=None)], True),
    ([_call("list_tasks", "{}"), _schedule()], True),
    ([], False),
    ([_schedule(), _schedule()], False),
    ([_schedule(until="2026-12-29")], False),
    ([_schedule(times=10)], False),
    ([_schedule(every_minutes="45")], False),
    ([_schedule(every_minutes=45.0)], False),
    ([_schedule(for_days=14.0)], False),
    ([_schedule(when="2026-12-16 09:30")], False),
    ([_schedule(when=900)], False),
    ([_schedule(days="mon")], False),
    ([_schedule(days=[["mon"]])], False),
    ([_without("window_end")], False),
    ([_call("schedule_task", "{not json")], False),
])
def test_judge(calls, passes):
    assert probe_schedule.judge(CASES[0], calls) is passes


@given(index=st.integers(0, 3), data=st.data(), text=st.text(),
       extra=st.one_of(st.integers(), st.text(), st.booleans()), name=st.one_of(
           st.sampled_from(sorted(SCHEDULE_TASK_TOOL["function"]["parameters"]["properties"])), st.text(min_size=1)))
def test_any_order_of_days_and_any_text_pass_and_any_extra_argument_misses(index, data, text, extra, name):
    case = CASES[index]
    days = data.draw(st.permutations(case["expected"]["days"]))
    arguments = {**case["expected"], "days": days, "text": text}
    assert probe_schedule.judge(case, [_call("schedule_task", json.dumps(arguments))])
    if name not in {"text"} | set(case["expected"]):
        arguments[name] = extra
        assert not probe_schedule.judge(case, [_call("schedule_task", json.dumps(arguments))])


def test_the_payload_is_a_production_turn_with_the_current_or_the_candidate_tool():
    persona = probe_schedule.load_persona()
    system, user = probe_schedule.turn_payload(CASES[0], persona)
    assert "## Current context" in system["content"]
    assert user["content"] == stamp_time(CASES[0]["text"], probe_schedule.NOW, "America/Lima")
    case = CASES[2]
    system, user = probe_schedule.turn_payload(case, persona)
    assert system == {"role": "system", "content": build_system_prompt(
        persona, (), language=case["language"], name=probe_schedule.NAMES[case["language"]],
        location="Lima", timezone="America/Lima", now=case["now"])}
    assert user == {"role": "user", "content": stamp_time(case["text"], case["now"], "America/Lima")}
    before = list(conversation.TURN_TOOLS)
    assert probe_schedule.turn_tools(None) is conversation.TURN_TOOLS
    candidate = copy.deepcopy(SCHEDULE_TASK_TOOL)
    candidate["function"]["description"] = "another"
    tools = probe_schedule.turn_tools(candidate)
    assert len(tools) == len(before)
    for original, got in zip(before, tools):
        assert got is (candidate if original is SCHEDULE_TASK_TOOL else original)
    assert conversation.TURN_TOOLS == before and SCHEDULE_TASK_TOOL in conversation.TURN_TOOLS


@pytest.mark.parametrize("mode, use_file, code", [
    ("right", True, 0), ("miss", True, 1), ("raise", True, 1), ("right", False, 0)])
def test_main_runs_each_case_three_times_on_the_first_two_general_models(monkeypatch, tmp_path, capsys, mode, use_file, code):
    candidate = copy.deepcopy(SCHEDULE_TASK_TOOL)
    candidate["function"]["description"] = "another"
    path = tmp_path / "tool.json"
    path.write_text(json.dumps(candidate))
    calls = []

    def answer(case, round_number):
        if len(calls) == 1 and mode == "raise":
            raise RuntimeError("boom")
        if len(calls) == 1 and mode == "miss":
            return _reply()
        return _turn(case, round_number)

    exit_code, clients = _run(monkeypatch, _scripted(calls, answer), ["--tool-file", str(path)] if use_file else [])
    assert exit_code == code
    out = capsys.readouterr().out
    assert [client[0] for client in clients] == ["prov0", "prov1"]
    assert len(calls) == len(CASES) * 3 * 2 * 2 - (mode != "right")
    for client, provider, kwargs in calls:
        link = next(link for link in LINKS if link["provider"] == provider)
        assert client == f"client-{provider}" and kwargs["model"] == link["model"]
        assert kwargs["temperature"] == config.AGENT_ROLES["general"].get("temperature")
        assert (kwargs["tools"] == probe_schedule.turn_tools(candidate)) if use_file else kwargs["tools"] is conversation.TURN_TOOLS
    assert out.count(f"— {path}" if use_file else "— current") == 2
    assert out.count("passes: yes") == (2 if code == 0 else 1) and out.count("passes: no") == (code == 1)
    assert ("miss [" in out) == (mode == "miss") and ("error [" in out) == (mode == "raise")


def test_the_probe_sends_a_links_effort_and_none_to_a_link_without_one(monkeypatch, capsys):
    log = []
    _run(monkeypatch, _scripted(log, _turn),
         links=[{"provider": "prov0", "model": "model0", "effort": "medium"}, {"provider": "prov1", "model": "model1"}])
    assert list(dict.fromkeys(provider for _, provider, _ in log)) == ["prov0", "prov1"]
    assert all(kwargs["effort"] == "medium" for _, provider, kwargs in log if provider == "prov0")
    assert all("effort" not in kwargs for _, provider, kwargs in log if provider == "prov1")


def test_each_run_is_a_whole_turn_answered_by_the_real_reminder_code_on_a_scratch_database(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    tool_messages = []
    for case in (CASES[4], CASES[6]):
        log = []
        _run(monkeypatch, _scripted(log, _turn), cases=[case])
        second = next(kwargs["messages"] for _, _, kwargs in log if kwargs["messages"][-1]["role"] == "tool")
        asked, answered = second[-2], second[-1]
        assert asked["role"] == "assistant" and asked["tool_calls"][0].function.name == "schedule_task"
        assert answered["tool_call_id"] == asked["tool_calls"][0].id
        tool_messages.append(answered["content"])
    assert tool_messages[0].startswith("Scheduled task [") and "2026-12-16 00:15" in tool_messages[0]
    assert tool_messages[1].startswith(NOT_SCHEDULED) and "15 or more" in tool_messages[1]
    capsys.readouterr()
    _run(monkeypatch, _scripted([], lambda case, n: _reply(_valid(case)) if n < 3 else _reply(text="ok")), cases=[CASES[4]])
    assert "miss [1/es]" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_a_turn_that_never_stops_calling_tools_is_a_miss_after_the_round_limit(monkeypatch, capsys):
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 3)
    log = []
    exit_code, _ = _run(monkeypatch, _scripted(log, lambda case, n: _reply(_call("list_tasks", "{}"))), cases=[CASES[0]])
    assert exit_code == 1 and len(log) == 3 * 3 * 2
    assert capsys.readouterr().out.count("kept calling tools after 3 rounds") == 6


def test_model_flags_choose_the_models_in_their_order_under_the_probe_timeout(monkeypatch):
    log = []
    flags = ["--model", "anthropic:claude-haiku-5-5", "--model", "deepseek:deepseek-chat"]
    _, clients = _run(monkeypatch, _scripted(log, lambda case, n: _reply(text="no")), flags, cases=[CASES[0]])
    assert clients == [("anthropic", 120), ("deepseek", 120)]
    assert [kwargs["model"] for _, _, kwargs in log] == ["claude-haiku-5-5"] * 3 + ["deepseek-chat"] * 3
    assert {provider for _, provider, _ in log} == {"anthropic", "deepseek"}
    _, clients = _run(monkeypatch, _scripted([], lambda case, n: _reply(text="no")), cases=[CASES[0]])
    assert clients == [("prov0", 120), ("prov1", 120)]


@pytest.mark.parametrize("spec", ["anthropic:", "nope:model"])
def test_a_model_flag_that_names_no_known_provider_is_refused_before_any_call(monkeypatch, capsys, spec):
    log = []
    exit_code, clients = _run(monkeypatch, _scripted(log, _turn), ["--model", spec])
    assert exit_code == 2 and "model:" in capsys.readouterr().err
    assert clients == [] and log == []


def test_each_model_prints_its_tokens_cache_reads_and_slowest_passing_call(monkeypatch, capsys):
    cached = lambda count: SimpleNamespace(cached_tokens=count)
    first = [_reply(_valid(CASES[0]), usage=_usage(100, 10, prompt_tokens_details=cached(40))),
             _reply(text="ok", usage=_usage(120, 5, prompt_cache_hit_tokens=30)),
             _reply(_valid(CASES[0]), usage=None),
             _reply(text="ok", usage=_usage(80, 4)),
             _reply(text="no", usage=_usage(50, 2, prompt_tokens_details=cached(10)))]
    scripts = {"prov0": first, "prov1": [_reply(text="no", usage=_usage(10, 1))] * 3}
    readings = iter([reading for seconds in (2.0, 1.0, 3.0, 0.5, 9.0, 1.0, 1.0, 1.0) for reading in (0.0, seconds)])
    monkeypatch.setattr(probe_schedule.time, "monotonic", lambda: next(readings))
    _run(monkeypatch, lambda client, provider, **kwargs: scripts[provider].pop(0), cases=[CASES[0]])
    out = capsys.readouterr().out
    assert out.index("tokens: 350 in, 21 out, 80 cache reads") < out.index("tokens: 30 in, 3 out, 0 cache reads")
    assert out.index("slowest passing call: 3.0 s") < out.index("slowest passing call: none")


def test_the_calls_of_a_run_that_ends_in_an_error_count_in_its_tokens(monkeypatch, capsys):
    def create(client, provider, **kwargs):
        if provider == "prov1":
            return _reply(text="no", usage=None)
        if kwargs["messages"][-1]["role"] == "tool":
            raise RuntimeError("boom")
        return _reply(_valid(CASES[0]), usage=_usage(7, 1, prompt_tokens_details=SimpleNamespace(cached_tokens=2)))
    _run(monkeypatch, create, cases=[CASES[0]])
    out = capsys.readouterr().out
    assert "error [" in out and "tokens: 21 in, 3 out, 6 cache reads" in out


_DIR, _MISSING = object(), object()
_GOOD = {"type": "function", "function": {"name": "schedule_task", "description": "d", "parameters": {}}}


def _good(**top):
    return {**_GOOD, **top}


@pytest.mark.parametrize("content", [
    _DIR, _MISSING, "{not json", "[]", '"x"',
    json.dumps(_good(type="other")),
    json.dumps(_good(function="f")),
    json.dumps(_good(function={**_GOOD["function"], "name": "list_tasks"})),
    json.dumps(_good(function={"name": "schedule_task", "parameters": {}})),
    json.dumps(_good(function={**_GOOD["function"], "parameters": []})),
])
def test_a_tool_file_that_is_not_a_schedule_task_definition_is_refused_before_any_call(monkeypatch, tmp_path, capsys, content):
    seen = []
    monkeypatch.setattr(probe_schedule, "_client", lambda *a, **k: seen.append("client"))
    monkeypatch.setattr(probe_schedule, "_create", lambda *a, **k: seen.append("create"))
    path = tmp_path / "tool.json"
    if content is _DIR:
        path.mkdir()
    elif content is not _MISSING:
        path.write_text(content)
    assert probe_schedule.main(["--tool-file", str(path)]) == 2
    assert "tool file:" in capsys.readouterr().err
    assert seen == []
