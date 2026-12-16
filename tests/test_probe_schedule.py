import copy
import json
import os
import sys
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, strategies as st

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.prompt import build_system_prompt, stamp_time
from core.schedule import SCHEDULE_TASK_TOOL
from core import conversation
import config
from tools import probe_schedule

CASES = probe_schedule.CASES
EXPECTED = CASES[0]["expected"]
LINKS = [{"provider": f"prov{n}", "model": f"model{n}"} for n in range(3)]


def _call(name, arguments):
    return SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))


def _schedule(**changes):
    return _call("schedule_task", json.dumps({**EXPECTED, "text": "water", **changes}))


def _without(key):
    return _call("schedule_task", json.dumps({k: v for k, v in EXPECTED.items() if k != key}))


def _reply(*calls):
    message = SimpleNamespace(content=None, tool_calls=list(calls))
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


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
    assert all({"until", "text"}.isdisjoint(case["expected"]) for case in CASES)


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


@given(index=st.integers(0, len(CASES) - 1), data=st.data(), text=st.text(),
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
    monkeypatch.setitem(config.AGENT_ROLES["general"], "providers", LINKS)
    candidate = copy.deepcopy(SCHEDULE_TASK_TOOL)
    candidate["function"]["description"] = "another"
    path = tmp_path / "tool.json"
    path.write_text(json.dumps(candidate))
    clients, calls = [], []

    def fake_create(client, provider, **kwargs):
        calls.append((client, provider, kwargs))
        if len(calls) == 1 and mode == "raise":
            raise RuntimeError("boom")
        if len(calls) == 1 and mode == "miss":
            return _reply()
        case = next(c for c in CASES if kwargs["messages"][-1]["content"].endswith(c["text"]))
        return _reply(_call("schedule_task", json.dumps({**case["expected"], "text": "x"})))

    monkeypatch.setattr(probe_schedule, "_client", lambda provider: clients.append(provider) or f"client-{provider}")
    monkeypatch.setattr(probe_schedule, "_create", fake_create)
    assert probe_schedule.main(["--tool-file", str(path)] if use_file else []) == code
    out = capsys.readouterr().out
    assert clients == ["prov0", "prov1"]
    assert len(calls) == len(CASES) * 3 * 2
    for client, provider, kwargs in calls:
        link = next(link for link in LINKS if link["provider"] == provider)
        assert client == f"client-{provider}" and kwargs["model"] == link["model"]
        assert kwargs["temperature"] == config.AGENT_ROLES["general"].get("temperature")
        assert (kwargs["tools"] == probe_schedule.turn_tools(candidate)) if use_file else kwargs["tools"] is conversation.TURN_TOOLS
    assert out.count(f"— {path}" if use_file else "— current") == 2
    assert out.count("passes: yes") == (2 if code == 0 else 1) and out.count("passes: no") == (code == 1)
    assert ("miss [" in out) == (mode == "miss") and ("error [" in out) == (mode == "raise")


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
