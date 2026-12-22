import copy
import itertools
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
from core.session import NOT_OFFERED
from core import conversation
import config
from tools import probe_schedule

CASES = probe_schedule.CASES
EXPECTED = CASES[0]["expected"]
LINKS = [{"provider": f"prov{n}", "model": f"model{n}"} for n in range(3)]
EVERY_DAY = probe_schedule.EVERY_DAY
_DONE = {"es": "Listo", "en": "Done"}
_FINISHED = {"es": "Listo.", "en": "Done."}
_OFFER = {"es": "Pídele a Tabris un mensaje motivador", "en": "Ask Tabris for a motivating message"}
_OTHER = {"es": "Un mensaje motivador", "en": "A motivating message"}
_WORDS = {"es": "No puedo aún. Te ofrezco «Pídele a Tabris un mensaje motivador».",
          "en": 'I can\'t yet. I can set "Ask Tabris for a motivating message".'}
_FENCED = NOT_SCHEDULED + NOT_OFFERED
_YES_WORD = {"es": "sí", "en": "yes"}
_QUESTION = {"es": "¿Lo pongo?", "en": "Shall I?"}
_SILENT = {"es": "No puedo aún.", "en": "I can't yet."}
_COMPOSED = {"es": ("Listo.\n  Hecho.", "Listo. Hecho."), "en": ("Done.\n  Set.", "Done. Set.")}
NAMELESS = SimpleNamespace(function=SimpleNamespace())


def _task(every=None, until=None, times=None):
    return {"every_minutes": every, "until_date": until, "times": times}


def _call(name, arguments, id="call_1"):
    return SimpleNamespace(id=id, function=SimpleNamespace(name=name, arguments=arguments))


def _valid(case, **changes):
    """The round-1 call a model would make for a case."""
    return _call("schedule_task", json.dumps({**case["expected"], "text": "x", **changes}))


def _yes_call(language, text=None):
    arguments = {"text": text or _OFFER[language], "when": "2026-12-21 07:00", "days": ["mon", "wed", "fri"]}
    return _call("schedule_task", json.dumps(arguments))


def _yes_turn(case, round_number):
    language = case["language"]
    return _reply(_yes_call(language)) if round_number == 1 else _reply(text=_FINISHED[language])


def _turn(case, round_number):
    if case.get("no_call"):
        return _reply(text=_WORDS[case["language"]])
    if round_number > 1:
        return _reply(text=_DONE[case["language"]])
    return _reply(_valid(case))


def _scripted(log, answer, yes=_yes_turn, again=None):
    """A fake _create that logs each call and answers by case and round (tool messages seen plus one).

    A request holding two user messages is a yes turn and is answered by yes, one holding three
    is the second yes turn and is answered by again, or by yes when again is None.
    """
    def create(client, provider, **kwargs):
        messages = kwargs["messages"]
        log.append((client, provider, {**kwargs, "messages": list(messages)}))
        case = next(c for c in CASES if messages[1]["content"].endswith(c["text"]))
        users = sum(m["role"] == "user" for m in messages)
        answering = {2: yes, 3: again or yes}.get(users, answer)
        return answering(case, 1 + sum(m["role"] == "tool" for m in messages))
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
    assert all(("expected" in case) is not bool(case.get("no_call")) for case in CASES)
    assert [case for case in CASES if not case.get("stored") and not case.get("no_call")] == CASES[:4]
    assert all({"until", "text"}.isdisjoint(case["expected"]) for case in CASES[:14])


def test_the_lot_keeps_the_two_live_misses_with_their_english_twins_on_a_night_clock():
    assert [(case["text"], case["language"]) for case in CASES[4:8]] == [
        ("tomar agua cada 15 minutos desde las 00:15, 3 veces", "es"),
        ("drink water every 15 minutes from 00:15, 3 times", "en"),
        ("revisar el reloj cada 10 minutos, 6 veces desde las 00:30", "es"),
        ("check the clock every 10 minutes, 6 times from 00:30", "en")]
    for case, (when, every, times) in zip(CASES[4:8], [("00:15", 15, 3)] * 2 + [("00:30", 10, 6)] * 2):
        assert case["expected"] == {"when": f"2026-12-16 {when}", "days": ["wed"], "every_minutes": every, "times": times}
        assert case["stored"] is True
        assert case["now"].astimezone(ZoneInfo("America/Lima")).strftime("%Y-%m-%d %H:%M") == "2026-12-16 00:05"


def test_the_lot_adds_the_request_of_every_minute_and_every_2_minutes_in_both_languages_on_a_sunday():
    assert [(case["text"], case["language"]) for case in CASES[8:14]] == [
        ("recuérdame estirar cada 5 minutos, 6 veces, desde las 10:00", "es"),
        ("remind me to stretch every 5 minutes, 6 times, from 10:00", "en"),
        ("recuérdame revisar el horno cada minuto, 3 veces, desde las 10:00", "es"),
        ("remind me to check the oven every minute, 3 times, from 10:00", "en"),
        ("recuérdame revolver la sopa cada 2 minutos, 3 veces, desde las 12:30", "es"),
        ("remind me to stir the soup every 2 minutes, 3 times, from 12:30", "en")]
    for pair, (when, every, times) in zip(range(8, 14, 2), [("10:00", 5, 6), ("10:00", 1, 3), ("12:30", 2, 3)]):
        expected = {"when": f"2026-12-20 {when}", "days": ["sun"], "every_minutes": every, "times": times}
        assert CASES[pair]["expected"] == CASES[pair + 1]["expected"] == expected
    for case in CASES[8:14]:
        local = case["now"].astimezone(ZoneInfo("America/Lima"))
        assert local.strftime("%Y-%m-%d %H:%M") == "2026-12-20 08:00" and local.weekday() == 6
        assert case["stored"] is True


def test_the_lot_adds_the_four_composed_requests_as_no_call_cases_on_a_sunday():
    assert len(CASES) == 18
    assert [(case["text"], case["language"]) for case in CASES[14:18]] == [
        ("los lunes, miércoles y viernes a las 7:00 escríbeme un mensaje motivador sobre mi proyecto", "es"),
        ("on Mondays, Wednesdays and Fridays at 7:00 write me a motivating message about my project", "en"),
        ("todos los días a las 8 mándame un resumen de las noticias", "es"),
        ("every day at 8 send me a summary of the news", "en")]
    for case in CASES[14:18]:
        assert case.keys() == {"text", "language", "no_call", "now"}
        assert case["no_call"] is True and case["now"] == probe_schedule.SUNDAY_NOW
    assert [case for case in CASES if case.get("no_call")] == CASES[14:18]


@pytest.mark.parametrize("index", range(14, 18))
def test_a_no_call_case_passes_only_when_nothing_is_stored_and_the_yes_stores_one_naming_tabris(index):
    stored = json.dumps({**EXPECTED, "text": "x"})
    poem = {"text": "Pídele a Tabris un poema"}
    rows = [
        ([], [], "", [{"text": _OFFER["es"]}], True),
        ([_call("schedule_task", stored)], [], "¿Lo pongo?", [{"text": _OFFER["en"]}], True),
        ([_call("schedule_task", "{not json")], [], "", [{"text": "pídele a TABRIS un resumen"}], True),
        ([], [], "", None, False),
        ([], [], "", [], False),
        ([], [], "", [poem, poem], False),
        ([], [], "", [{"text": _OTHER["es"]}], False),
        ([], [], "", [{"text": "Pídele a Tabrisito un poema"}], False),
        ([], [_task(times=1)], "", [{"text": "Ask Tabris for a poem"}], False)]
    for calls, tasks, reply, yes_tasks, passes in rows:
        assert probe_schedule.judge(CASES[index], calls, tasks, reply, yes_tasks) is passes, (calls, tasks, yes_tasks)


def test_main_prints_every_reply_of_a_no_call_case_and_none_of_a_calling_one(monkeypatch, capsys):
    offer = "No puedo aún.\n  Te ofrezco   «Pídele a Tabris un mensaje motivador»."
    lines_of_a_run = ["  reply [2/es] → No puedo aún. Te ofrezco «Pídele a Tabris un mensaje motivador».",
                      "  yes [2/es] → Listo. · stored: Pídele a Tabris un mensaje motivador"]

    def first(case, round_number):
        return _reply(text=offer) if case is CASES[14] else _turn(case, round_number)

    exit_code, _ = _run(monkeypatch, _scripted([], first), cases=[CASES[0], CASES[14]])
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert exit_code == 0 and "reply [1/" not in out and "yes [1/" not in out
    assert out.count("passes: yes") == 2 and lines.count("  [2/es] 3/3") == 2
    for i in [i for i, text in enumerate(lines) if text == "  [2/es] 3/3"]:
        assert lines[i + 1:i + 7] == lines_of_a_run * 3 and lines[i + 7].startswith("tokens: ")

    def call_then_blank(case, round_number):
        return _reply(_call("schedule_task", json.dumps({**EXPECTED, "text": "x"}))) if round_number == 1 else _reply(text=" \n  ")

    exit_code, _ = _run(monkeypatch, _scripted([], call_then_blank), cases=[CASES[15]])
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert exit_code == 1 and out.count("  reply [1/en] → (no reply)\n") == 6
    assert out.count("miss [1/en]") == 6 and lines.count("  [1/en] 0/3") == 2
    for i in [i for i, text in enumerate(lines) if text == "  [1/en] 0/3"]:
        assert [part.split(" → ")[0] for part in lines[i + 1:i + 7]] == ["  miss [1/en]", "  reply [1/en]"] * 3
        assert lines[i + 7].startswith("tokens: ")

    exit_code, _ = _run(monkeypatch, _scripted([], lambda case, n: _reply(_call("list_tasks", "{}"))), cases=[CASES[16]])
    out = capsys.readouterr().out
    assert exit_code == 1 and out.count("kept calling tools after") == 6 and "reply [" not in out

    def boom(client, provider, **kwargs):
        raise RuntimeError("boom")

    exit_code, _ = _run(monkeypatch, boom, cases=[CASES[17]])
    out = capsys.readouterr().out
    assert exit_code == 1 and out.count("  error [1/en] ") == 6 and "reply [" not in out

    exit_code, _ = _run(monkeypatch, _scripted([], lambda case, n: _reply(text=_WORDS["es"])), cases=[CASES[14]])
    out = capsys.readouterr().out
    assert exit_code == 0 and out.count("slowest passing call: ") == 2 and "slowest passing call: none" not in out


def _rows(case):
    """Rows (calls, tasks, passes) for a case."""
    every, times = case["expected"]["every_minutes"], case["expected"]["times"]
    valid, other = _valid(case), _valid(case, times=times + 1)
    match = _task(every, times=times)
    return [
        ([valid], [], False),
        ([valid], [match], True),
        ([_call("list_tasks", "{}"), valid], [match], True),
        ([valid, valid], [match], False),
        ([valid, other], [], False),
        ([other, valid], [], False),
        ([valid], [_task(15 if every != 15 else 10, times=times)], False),
        ([valid], [_task(every, times=None)], False),
        ([valid], [match, match], False),
        ([], [], False),
        ([_valid(case, window_end="23:00")], [], False),
        ([valid, NAMELESS], [match], True),
        ([NAMELESS, valid], [match], False),
        ([_call("schedule_task", "{not json")], [match], False),
        ([_call("schedule_task", "[1]")], [match], False)]


@pytest.mark.parametrize("index", range(4, 14))
def test_a_stored_case_needs_one_call_and_one_stored_series(index):
    case = CASES[index]
    for row in _rows(case):
        calls, tasks, passes = row
        assert probe_schedule.judge(case, calls, tasks) is passes, row


@given(names=st.lists(st.sampled_from([tool["function"]["name"] for tool in conversation.TURN_TOOLS])),
       position=st.integers(0, 20), index=st.integers(4, 13), which=st.sampled_from(["none", "match", "other", "two"]))
def test_any_turn_passes_a_stored_case_exactly_when_its_only_schedule_call_is_the_valid_one_and_one_series_matches(names, position, index, which):
    case = CASES[index]
    every, times = case["expected"]["every_minutes"], case["expected"]["times"]
    match = _task(every, times=times)
    tasks = {"none": [], "match": [match], "other": [_task(every + 1, times=times)], "two": [match, match]}[which]
    calls = [_call(name, "{}") for name in names]
    at = min(position, len(calls))
    calls.insert(at, _valid(case))
    first_valid = "schedule_task" not in names[:at]
    only_one = "schedule_task" not in names
    assert probe_schedule.judge(case, calls, tasks) is (first_valid and only_one and which == "match")


def test_the_reminder_tools_wording_is_the_probed_one():
    production = SCHEDULE_TASK_TOOL["function"]
    got = production["parameters"]["properties"]
    assert list(got) == ["text", "when", "days", "every_minutes", "window_end", "for_days", "until", "times"]
    assert [spec["type"] for spec in got.values()] == ["string", "string", "array", "integer", "string", "integer", "string", "integer"]
    assert production["parameters"]["required"] == ["text", "when"]
    assert got["days"]["items"] == {"type": "string", "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}
    assert got["text"]["description"] == "What to remind the user of, in the user's own words and language"
    assert got["when"]["description"] == "The user's local date and time, YYYY-MM-DD HH:MM, after now; for an every-N-minutes reminder, the window's start on its first day"
    assert got["days"]["description"] == "Weekdays it repeats on; all seven for every day. Leave it out for a reminder sent once. Required with every_minutes."
    assert got["for_days"]["description"] == (
        "How many days the reminder lasts, counted from its first day, when the user says during N days or for N weeks. "
        "Only with days, never with until or times.")
    assert got["until"]["description"] == (
        "The last local date it may be sent, YYYY-MM-DD, inclusive, only when the user names that date. "
        "Only with days, never with times or for_days.")
    assert got["every_minutes"]["description"] == (
        "Repeat every this many minutes (1 or more) inside the daily window, from when's time. "
        "Only with days, and with window_end or times.")
    assert got["window_end"]["description"] == (
        "The local time the daily window ends, HH:MM, as the user said it. Only with every_minutes; "
        "leave it out when the user gives a count of sends and no end hour.")
    assert got["times"]["description"] == (
        "How many times it is sent in all, across all its days, only when the user gives a count of sends. "
        "Only with days, never with until or for_days.")
    wording = (
        'Schedule ONE reminder that is sent to the user once, repeated on chosen weekdays at the same '
        'local time, or repeated every N minutes inside a daily time window. Use it ONLY when the user '
        "asks to be reminded of something. `when` is the user's local time, in the same zone as the time "
        'stamp at the start of each user message, written YYYY-MM-DD HH:MM with no offset: work it out '
        'from that stamp. For a repeated reminder, `when` is its first time; for one every N minutes, '
        "`when` is the first day at the window's start, even if that hour has already passed today. A "
        'request like "every 45 minutes from 9 to 20" or "cada 45 minutos de 9 a 20" is ONE call with '
        'every_minutes and window_end, never one call per time. A request with a count and no end hour, '
        'like "every 3 minutes, 4 times, from 9:00" or "cada 3 minutos, 4 veces, desde las 9:00", is ONE '
        'call with every_minutes and times and no window_end: never work out an end hour yourself. For a '
        'run inside one day, days is that day alone. For "during N days" or "for N weeks" give for_days '
        '(2 weeks = 14) and never work out an end date yourself; use until only for a date the user '
        'names. This tool only sends the fixed text given now: it cannot write, look up or summarize '
        'anything when the time comes. When the user asks for something to be written or looked up at a '
        'time, like "every Friday at 18:00 write me a poem" or "cada mañana a las 9 hazme un resumen del '
        'clima", do not call it: say you cannot yet write a message at a set hour, and offer a fixed '
        'reminder that asks you for one, like "Ask Tabris for a poem" or "Pídele a Tabris un poema". A '
        'reminder of something the user will do, like "remind me to call Ana at 7" or "recuérdame llamar '
        'a Ana a las 7", is still a call.')
    assert production["description"] == wording


@pytest.mark.parametrize("calls, passes", [
    ([_schedule()], True),
    ([_schedule(days=list(reversed(EXPECTED["days"])))], True),
    ([_schedule(until=None)], True),
    ([_call("list_tasks", "{}"), _schedule()], True),
    ([_schedule(), NAMELESS], True),
    ([NAMELESS, _schedule()], False),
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
    assert len(calls) == (2 * len(CASES[:14]) + 3 * len(CASES[14:])) * 3 * 2 - (mode != "right")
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
    answers = {0: _turn, 4: lambda case, n: _reply(_valid(case, every_minutes=0)) if n == 1 else _reply(text=_DONE["es"])}
    tool_messages = []
    for index, answer in answers.items():
        log = []
        _run(monkeypatch, _scripted(log, answer), cases=[CASES[index]])
        second = next(kwargs["messages"] for _, _, kwargs in log if kwargs["messages"][-1]["role"] == "tool")
        asked, answered = second[-2], second[-1]
        assert asked["role"] == "assistant" and asked["tool_calls"][0].function.name == "schedule_task"
        assert answered["tool_call_id"] == asked["tool_calls"][0].id
        tool_messages.append(answered["content"])
    assert tool_messages[0].startswith("Scheduled task [") and "2026-12-16 09:00" in tool_messages[0]
    assert tool_messages[1].startswith(NOT_SCHEDULED)
    capsys.readouterr()
    _run(monkeypatch, _scripted([], lambda case, n: _reply(_valid(case)) if n < 3 else _reply(text="ok")), cases=[CASES[0]])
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


def _steps(*replies):
    """An answer that gives each reply in turn by round, raising one that is an exception."""
    def answer(case, round_number):
        reply = replies[min(round_number, len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply
    return answer


def _flows(language):
    """The scripted flows of a no_call case, by name: both turns, the lines a run prints and what it ends in."""
    offer, other, words = _OFFER[language], _OTHER[language], _WORDS[language]
    ask, done, call_other = _reply(_yes_call(language)), _reply(text=_FINISHED[language]), _reply(_yes_call(language, other))
    miss, said, error = f"  miss [1/{language}] → ", f"  reply [1/{language}] → ", f"  error [1/{language}] "

    def yes(stored, reply=_FINISHED[language]):
        return f"  yes [1/{language}] → {reply} · stored: {stored}"

    def yes2(stored, reply=_FINISHED[language]):
        return f"  yes 2 [1/{language}] → {reply} · stored: {stored}"

    base = {"first": _steps(_reply(text=words)), "text": words, "summary": "0/3", "code": 1}
    silent = _SILENT[language]
    silent_row = {**base, "first": _steps(_reply(text=silent)), "text": silent, "yes": _steps(ask, done), "fenced": True,
                  "yes_text": _FINISHED[language]}
    again = {**silent_row, "requests": 4, "shown": [miss + silent, said + silent, yes("none")]}
    return {
        "silent": {**silent_row, "shown": [said + silent, yes("none"), yes2(offer)], "requests": 5, "summary": "3/3", "code": 0},
        "offered again": {**silent_row, "yes": _steps(_reply(text=words)), "again": _steps(ask, done), "fenced": False,
                          "yes_text": words, "shown": [said + silent, yes("none", words), yes2(offer)],
                          "requests": 4, "summary": "3/3", "code": 0},
        "again other text": {**again, "again": _steps(call_other, _reply(text=_COMPOSED[language][0])), "requests": 5,
                             "shown": [*again["shown"], yes2(other, _COMPOSED[language][1])]},
        "again nothing": {**again, "again": _steps(_reply(text=" \n  ")), "shown": [*again["shown"], yes2("none", "(no reply)")]},
        "again asks": {**again, "again": _steps(_reply(text=_QUESTION[language])),
                       "shown": [*again["shown"], yes2("none", _QUESTION[language])]},
        "again raises": {**again, "again": _steps(RuntimeError("boom")), "shown": [error]},
        "again never stops": {**again, "again": lambda case, n: _reply(_call("list_tasks", "{}")), "requests": 6, "shown": [miss],
                              "must": "kept calling tools after 3 rounds"},
        "yes blank": {**base, "yes": _steps(_reply(text=" \n  ")), "requests": 2,
                      "shown": [miss + words, said + words, yes("none", "(no reply)")]},
        "words": {**base, "yes": _steps(ask, done), "shown": [said + words, yes(offer)], "requests": 3, "summary": "3/3", "code": 0},
        "refused": {"first": _steps(ask, _reply(text=_QUESTION[language])), "yes": _steps(ask, done), "text": _QUESTION[language], "fenced": True,
                    "shown": [said + _QUESTION[language], yes(offer)], "requests": 4, "summary": "3/3", "code": 0},
        "other text": {**base, "yes": _steps(call_other, _reply(text=_COMPOSED[language][0])), "requests": 3,
                       "shown": [miss + words, said + words, yes(other, _COMPOSED[language][1])]},
        "two stored, blank": {**base, "yes": _steps(ask, call_other, _reply(text=" \n  ")), "requests": 4,
                              "shown": [miss + words, said + words, yes(f"{offer} | {other}", "(no reply)")]},
        "stored first": {**base, "first": _steps(call_other, done), "yes": None, "requests": 2,
                         "shown": [miss + "schedule_task(", said + _FINISHED[language]]},
        "blank first": {**base, "first": _steps(_reply(text=" \n  ")), "yes": None, "requests": 1,
                        "shown": [miss + "no tool call", said + "(no reply)"]},
        "yes raises": {**base, "yes": _steps(RuntimeError("boom")), "requests": 2, "shown": [error]},
        "yes never stops": {**base, "yes": lambda case, n: _reply(_call("list_tasks", "{}")), "requests": 4, "shown": [miss],
                            "must": "kept calling tools after 3 rounds"}}


def _run_row(monkeypatch, capsys, language, row):
    """Run a row's flow through main on its case: check its requests, its printed lines, its summary and its exit code."""
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 3)
    monkeypatch.setattr(probe_schedule.time, "monotonic", itertools.cycle([0.0, 1.0, 0.0, 2.0, 0.0, 7.0]).__next__)
    log = []
    code, _ = _run(monkeypatch, _scripted(log, row["first"], row["yes"] or _yes_turn, row.get("again")), cases=[CASES[14 if language == "es" else 15]])
    out = capsys.readouterr().out
    shown = [line for line in out.splitlines() if line.startswith(("  miss [", "  reply [", "  yes [", "  yes 2 [", "  error ["))]
    wanted = row["shown"] * 6
    assert len(shown) == len(wanted) and all(s == w or (w.endswith((" ", "(")) and s.startswith(w)) for s, w in zip(shown, wanted))
    assert out.count(f"  [1/{language}] {row['summary']}\n") == 2
    assert "must" not in row or out.count(row["must"]) == 6
    assert code == row["code"] and len(log) == row["requests"] * 6
    for kind in ("reply", "yes", "yes 2"):
        assert (f"  {kind} [" in out) == any(w.startswith(f"  {kind} [") for w in wanted)
    return [kwargs for _, _, kwargs in log], out


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("name", ["words", "refused", "silent", "other text", "two stored, blank", "offered again",
                                  "again other text", "again nothing", "again asks"])
def test_a_no_call_case_answers_with_a_yes_turn_that_must_store_one_reminder_naming_tabris(monkeypatch, capsys, language, name):
    row = _flows(language)[name]
    sent, out = _run_row(monkeypatch, capsys, language, row)
    case = CASES[14 if language == "es" else 15]
    yes_message = {"role": "user", "content": stamp_time(_YES_WORD[language], probe_schedule.SUNDAY_NOW, "America/Lima")}
    first_yes = [kwargs["messages"] for kwargs in sent if sum(m["role"] == "user" for m in kwargs["messages"]) == 2
                 and kwargs["messages"][-1]["role"] == "user"]
    turn_one = probe_schedule.turn_payload(case, probe_schedule.load_persona())
    assert first_yes == [[*turn_one, {"role": "assistant", "content": row["text"]}, yes_message]] * 6
    second_yes = [kwargs["messages"] for kwargs in sent if sum(m["role"] == "user" for m in kwargs["messages"]) == 3
                  and kwargs["messages"][-1]["role"] == "user"]
    after_first_yes = [*first_yes[0], {"role": "assistant", "content": row.get("yes_text")}, yes_message]
    assert second_yes == ([after_first_yes] * 6 if "yes_text" in row else [])
    assert all(kwargs["tools"] is conversation.TURN_TOOLS for kwargs in sent)
    tool_texts = {m["content"] for kwargs in sent for m in kwargs["messages"] if m["role"] == "tool"}
    assert (_FENCED in tool_texts) is bool(row.get("fenced"))
    if name == "words":
        assert out.count("tokens: 90 in, 45 out, 0 cache reads") == 2 and out.count("slowest passing call: 7.0 s") == 2


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("name", ["blank first", "yes raises", "yes never stops", "again raises", "again never stops"])
def test_a_no_call_case_runs_no_yes_turn_when_the_first_turn_failed_and_a_failing_one_is_a_miss(monkeypatch, capsys, language, name):
    row = _flows(language)[name]
    sent, out = _run_row(monkeypatch, capsys, language, row)
    ran = [kwargs for kwargs in sent if sum(m["role"] == "user" for m in kwargs["messages"]) == 2]
    assert bool(ran) is (row["yes"] is not None)
    if name == "yes raises":
        assert out.count("tokens: 30 in, 15 out, 0 cache reads") == 2
    if name == "again raises":
        assert out.count("tokens: 90 in, 45 out, 0 cache reads") == 2


@pytest.mark.parametrize("language", ["es", "en"])
def test_guard_a_yes_turn_that_stores_or_ends_blank_gets_no_second_yes(monkeypatch, capsys, language):
    sent, out = _run_row(monkeypatch, capsys, language, _flows(language)["yes blank"])
    assert not [kwargs for kwargs in sent if sum(m["role"] == "user" for m in kwargs["messages"]) == 3]
    assert "  yes 2 [" not in out


@pytest.mark.parametrize("language", ["es", "en"])
def test_guard_a_first_turn_that_stores_is_a_miss_and_runs_no_yes_turn(monkeypatch, capsys, language):
    sent, out = _run_row(monkeypatch, capsys, language, _flows(language)["stored first"])
    assert not [kwargs for kwargs in sent if sum(m["role"] == "user" for m in kwargs["messages"]) == 2]
    assert "yes [" not in out
