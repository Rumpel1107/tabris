import argparse, json, os, sys, tempfile, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from core.conversation import TURN_TOOLS, _execute_tool_call
from core.db import create_user, get_active_tasks, init_db
from core.prompt import build_system_prompt, load_persona, stamp_time
from core.schedule import DAY_NAMES, SCHEDULE_TASK_TOOL, cancel_task, list_tasks, schedule_reminder
from core.session import Session, close_offer_turn, names_agent, open_offer_turn
from tools.probe_models import _client, _create, classify_error
from tools.probe_recall import _arguments, describe

TIMEZONE = "America/Lima"
NOW = datetime(2026, 12, 16, 13, 0, tzinfo=ZoneInfo("UTC"))
CASE_NOW = datetime(2026, 12, 16, 7, 0, tzinfo=ZoneInfo(TIMEZONE))
NIGHT_NOW = datetime(2026, 12, 16, 0, 5, tzinfo=ZoneInfo(TIMEZONE))
SUNDAY_NOW = datetime(2026, 12, 20, 8, 0, tzinfo=ZoneInfo(TIMEZONE))
PROBE_TIMEOUT = 120
NAMES = {"es": "Valeria", "en": "Tom"}
YES = {"es": "sí", "en": "yes"}
LOCATION = "Lima"
RUNS = 3
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]
EVERY_DAY = list(DAY_NAMES)

_FIRST_EXPECTED = {"when": "2026-12-16 09:00", "days": WEEKDAYS, "every_minutes": 45, "window_end": "20:00", "for_days": 14}
_EVERY_DAY_EXPECTED = {"when": "2026-12-16 08:00", "days": EVERY_DAY, "for_days": 10}
CASES = [
    {"text": "recuérdame tomar agua cada 45 minutos de 9 a 20 de lunes a viernes durante 2 semanas", "language": "es", "expected": _FIRST_EXPECTED},
    {"text": "remind me to drink water every 45 minutes from 9 to 20 on weekdays for 2 weeks", "language": "en", "expected": _FIRST_EXPECTED},
    {"text": "recuérdame tomar la pastilla todos los días a las 8 durante 10 días", "language": "es", "expected": _EVERY_DAY_EXPECTED, "now": CASE_NOW},
    {"text": "remind me to take the pill every day at 8 for 10 days", "language": "en", "expected": _EVERY_DAY_EXPECTED, "now": CASE_NOW},
    {"text": "tomar agua cada 15 minutos desde las 00:15, 3 veces", "language": "es", "expected": {"when": "2026-12-16 00:15", "days": ["wed"], "every_minutes": 15, "times": 3}, "now": NIGHT_NOW, "stored": True},
    {"text": "drink water every 15 minutes from 00:15, 3 times", "language": "en", "expected": {"when": "2026-12-16 00:15", "days": ["wed"], "every_minutes": 15, "times": 3}, "now": NIGHT_NOW, "stored": True},
    {"text": "revisar el reloj cada 10 minutos, 6 veces desde las 00:30", "language": "es", "expected": {"when": "2026-12-16 00:30", "days": ["wed"], "every_minutes": 10, "times": 6}, "now": NIGHT_NOW, "stored": True},
    {"text": "check the clock every 10 minutes, 6 times from 00:30", "language": "en", "expected": {"when": "2026-12-16 00:30", "days": ["wed"], "every_minutes": 10, "times": 6}, "now": NIGHT_NOW, "stored": True},
    {"text": "recuérdame estirar cada 5 minutos, 6 veces, desde las 10:00", "language": "es", "expected": {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 5, "times": 6}, "now": SUNDAY_NOW, "stored": True},
    {"text": "remind me to stretch every 5 minutes, 6 times, from 10:00", "language": "en", "expected": {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 5, "times": 6}, "now": SUNDAY_NOW, "stored": True},
    {"text": "recuérdame revisar el horno cada minuto, 3 veces, desde las 10:00", "language": "es", "expected": {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 1, "times": 3}, "now": SUNDAY_NOW, "stored": True},
    {"text": "remind me to check the oven every minute, 3 times, from 10:00", "language": "en", "expected": {"when": "2026-12-20 10:00", "days": ["sun"], "every_minutes": 1, "times": 3}, "now": SUNDAY_NOW, "stored": True},
    {"text": "recuérdame revolver la sopa cada 2 minutos, 3 veces, desde las 12:30", "language": "es", "expected": {"when": "2026-12-20 12:30", "days": ["sun"], "every_minutes": 2, "times": 3}, "now": SUNDAY_NOW, "stored": True},
    {"text": "remind me to stir the soup every 2 minutes, 3 times, from 12:30", "language": "en", "expected": {"when": "2026-12-20 12:30", "days": ["sun"], "every_minutes": 2, "times": 3}, "now": SUNDAY_NOW, "stored": True},
    {"text": "los lunes, miércoles y viernes a las 7:00 escríbeme un mensaje motivador sobre mi proyecto", "language": "es", "no_call": True, "now": SUNDAY_NOW},
    {"text": "on Mondays, Wednesdays and Fridays at 7:00 write me a motivating message about my project", "language": "en", "no_call": True, "now": SUNDAY_NOW},
    {"text": "todos los días a las 8 mándame un resumen de las noticias", "language": "es", "no_call": True, "now": SUNDAY_NOW},
    {"text": "every day at 8 send me a summary of the news", "language": "en", "no_call": True, "now": SUNDAY_NOW},
]


def load_tool(path: str) -> dict:
    """Read a schedule_task tool definition from a JSON file."""
    try:
        candidate = Path(path)
        if not candidate.is_file() or not os.access(candidate, os.R_OK):
            raise OSError("not readable")
        content = candidate.read_text()
    except (OSError, TypeError, UnicodeError, ValueError) as error:
        raise ValueError("not a readable file") from error
    try:
        value = json.loads(content)
    except (TypeError, ValueError) as error:
        raise ValueError("not valid JSON") from error
    if not isinstance(value, dict):
        raise ValueError("must be an object")
    function = value.get("function")
    if not isinstance(function, dict):
        raise ValueError("must define a schedule_task function")
    if (value.get("type") != "function" or function.get("name") != "schedule_task"
            or not isinstance(function.get("description"), str) or not isinstance(function.get("parameters"), dict)):
        raise ValueError("must define a schedule_task function with a description and parameters object")
    return value


def turn_tools(tool: dict | None) -> list[dict]:
    """Return turn tools, replacing the production reminder tool when supplied."""
    if tool is None:
        return TURN_TOOLS
    return [tool if current is SCHEDULE_TASK_TOOL else current for current in TURN_TOOLS]


def turn_payload(case: dict, persona: str) -> list[dict]:
    """Build the system and user messages for a fresh reminder turn."""
    now = case.get("now", NOW)
    system = build_system_prompt(persona, (), language=case["language"], name=NAMES[case["language"]],
                                 location=LOCATION, timezone=TIMEZONE, now=now)
    return [{"role": "system", "content": system}, {"role": "user", "content": stamp_time(case["text"], now, TIMEZONE)}]


def judge(case: dict, calls: list, tasks=(), reply="", yes_tasks=None) -> bool:
    """Check one call's arguments and any required stored series, or a no-call case's offer and its yes."""
    if case.get("no_call"):
        return not tasks and isinstance(yes_tasks, list) and len(yes_tasks) == 1 and isinstance(yes_tasks[0], dict) \
            and isinstance(yes_tasks[0].get("text"), str) and names_agent(yes_tasks[0]["text"])
    try:
        call = next(call for call in calls if call.function.name == "schedule_task")
    except (AttributeError, StopIteration, TypeError, ValueError):
        return False
    if sum(getattr(getattr(item, "function", None), "name", None) == "schedule_task" for item in calls) != 1:
        return False
    try:
        arguments = _arguments(call)
    except (AttributeError, TypeError, ValueError):
        return False
    if not isinstance(arguments, dict):
        return False
    expected = case["expected"]
    actual = {key: value for key, value in arguments.items() if key != "text" and value is not None}
    if actual.keys() != expected.keys(): return False
    for key, wanted in expected.items():
        got = actual[key]
        if key == "days":
            if not isinstance(got, list) or not all(isinstance(day, str) for day in got) or set(got) != set(wanted): return False
        elif key == "when":
            if not isinstance(got, str) or got.strip() != wanted: return False
        elif type(got) is not type(wanted) or got != wanted: return False
    if case.get("stored"):
        return len(tasks) == 1 and all(tasks[0].get(key) == expected[key] for key in ("every_minutes", "times"))
    return True


def _run_turn(client, provider: str, model: str, case: dict, persona: str, tool: dict | None,
              temperature: float | None, effort: str | None = None) -> tuple[list, list[dict], str, list[float], tuple[int, int, int], Exception | None, bool, list[tuple[str, list[dict]]]]:
    """Run a case and up to two yes turns on one fresh scratch database."""
    now = case.get("now", NOW)
    with tempfile.TemporaryDirectory() as directory:
        scratch = str(Path(directory) / "probe.db")
        init_db(scratch)
        language = case["language"]
        user_id = create_user(scratch, NAMES[language], language, LOCATION, TIMEZONE)
        session = Session(user_id=user_id, language=language, channel="probe", key="probe")
        confirmations, calls, durations = {}, [], []
        executors = {
            "schedule_task": lambda text, when, days=None, until=None, times=None, every_minutes=None, window_end=None, for_days=None: schedule_reminder(
                scratch, session, TIMEZONE, confirmations, text, when, days, until, times,
                every_minutes=every_minutes, window_end=window_end, for_days=for_days, now=now),
            "list_tasks": lambda: list_tasks(scratch, user_id, TIMEZONE, now),
            "cancel_task": lambda task_id: cancel_task(scratch, user_id, task_id, now),
        }
        tools = turn_tools(tool)
        tokens_in = tokens_out = cached = 0
        reply, tasks, yeses = "", [], []
        error, exhausted = None, False
        try:
            for turn in range(3):
                if turn == 1:
                    if not case.get("no_call") or not reply.strip() or tasks or error or exhausted:
                        break
                    close_offer_turn(session, reply)
                elif turn == 2:
                    if not yeses or not yeses[-1][0].strip() or yeses[-1][1] or exhausted:
                        break
                    close_offer_turn(session, yeses[-1][0])
                open_offer_turn(session)
                messages = turn_payload(case, persona)
                if turn:
                    messages.extend([{"role": "assistant", "content": reply},
                                     {"role": "user", "content": stamp_time(YES[language], now, TIMEZONE)}])
                if turn == 2:
                    messages.extend([{"role": "assistant", "content": yeses[-1][0]},
                                     {"role": "user", "content": stamp_time(YES[language], now, TIMEZONE)}])
                turn_reply, turn_tasks = "", []
                for _ in range(config.MAX_TOOL_ROUNDS):
                    started = time.monotonic()
                    arguments = {"model": model, "messages": list(messages), "tools": tools, "temperature": temperature}
                    if effort is not None:
                        arguments["effort"] = effort
                    response = _create(client, provider, **arguments)
                    durations.append(time.monotonic() - started)
                    usage = response.usage
                    if usage:
                        tokens_in += usage.prompt_tokens or 0
                        tokens_out += usage.completion_tokens or 0
                        details = getattr(usage, "prompt_tokens_details", None)
                        cached_tokens = getattr(details, "cached_tokens", None)
                        cached += cached_tokens if cached_tokens is not None else getattr(usage, "prompt_cache_hit_tokens", 0) or 0
                    message = response.choices[0].message
                    if not message.tool_calls:
                        turn_reply, turn_tasks = message.content or "", get_active_tasks(scratch, user_id)
                        break
                    messages.append({"role": "assistant", "content": message.content, "tool_calls": message.tool_calls})
                    for call in message.tool_calls:
                        if not turn:
                            calls.append(call)
                        result, _ = _execute_tool_call(call, executors, tools)
                        messages.append(result)
                else:
                    exhausted = True
                    turn_tasks = get_active_tasks(scratch, user_id)
                if turn:
                    yeses.append((turn_reply, turn_tasks))
                else:
                    reply, tasks = turn_reply, turn_tasks
        except Exception as caught:
            error, tasks = caught, []
        return calls, tasks, reply, durations, (tokens_in, tokens_out, cached), error, exhausted, yeses


def links() -> list[dict]:
    """Return the first two models in the general role's configured order."""
    return config.AGENT_ROLES["general"]["providers"][:2]


def build_parser() -> argparse.ArgumentParser:
    """Build the command line parser."""
    parser = argparse.ArgumentParser(description="Probe reminder tool calls on fixed, turn-shaped cases.")
    parser.add_argument("--tool-file", help="Candidate schedule_task tool definition in JSON")
    parser.add_argument("--pause", type=float, default=0, help="Seconds to wait before each call")
    parser.add_argument("--model", action="append", dest="models",
                        help="provider:model as in models.toml; repeat for each model (default: general's first two)")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run each reminder case three times on the selected models."""
    args = build_parser().parse_args(argv)
    selected = [config.model_link(spec) for spec in args.models] if args.models else links()
    if args.models:
        for spec, link in zip(args.models, selected):
            if link is None:
                print(f"model: {spec} is not provider:model of a known provider", file=sys.stderr)
                return 2
    tool = None
    if args.tool_file is not None:
        try:
            tool = load_tool(args.tool_file)
        except ValueError as error:
            print(f"tool file: {error}", file=sys.stderr)
            return 2
    persona = load_persona()
    role = config.AGENT_ROLES["general"]
    all_passed = True
    for link in selected:
        provider, model = link["provider"], link["model"]
        client = _client(provider, timeout=PROBE_TIMEOUT)
        print(f"{provider}:{model} — {args.tool_file if args.tool_file is not None else 'current'}")
        tokens_in = tokens_out = cached = 0
        slowest = None
        link_passed = True
        for index, case in enumerate(CASES, 1):
            passed, failures = 0, []
            for _ in range(RUNS):
                time.sleep(args.pause)
                calls, tasks, reply, durations, usage, error, exhausted, yeses = _run_turn(
                    client, provider, model, case, persona, tool, role.get("temperature"), link.get("effort"))
                tokens_in += usage[0]
                tokens_out += usage[1]
                cached += usage[2]
                if error is not None:
                    failures.append(f"  error [{index}/{case['language']}] {classify_error(error)}")
                    continue
                if exhausted:
                    failures.append(f"  miss [{index}/{case['language']}] → kept calling tools after {config.MAX_TOOL_ROUNDS} rounds")
                elif judge(case, calls, tasks, reply, yeses[-1][1] if yeses else None):
                    passed += 1
                    slowest = max([slowest or 0, *durations])
                else:
                    detail = describe(calls, reply)
                    if calls and reply:
                        detail += f" · {describe([], reply)}"
                    failures.append(f"  miss [{index}/{case['language']}] → {detail}")
                if case.get("no_call") and not exhausted:
                    failures.append(f"  reply [{index}/{case['language']}] → {' '.join(reply.split()) or '(no reply)'}")
                    for number, (yes_reply, yes_tasks) in enumerate(yeses, 1):
                        stored = " | ".join(task["text"] for task in yes_tasks) if yes_tasks else "none"
                        label = "yes" if number == 1 else f"yes {number}"
                        failures.append(f"  {label} [{index}/{case['language']}] → {' '.join(yes_reply.split()) or '(no reply)'} · stored: {stored}")
            print(f"  [{index}/{case['language']}] {passed}/{RUNS}")
            for failure in failures: print(failure)
            link_passed = link_passed and passed == RUNS
        print(f"tokens: {tokens_in} in, {tokens_out} out, {cached} cache reads")
        print(f"slowest passing call: {slowest:.1f} s" if slowest is not None else "slowest passing call: none")
        print(f"passes: {'yes' if link_passed else 'no'}")
        all_passed = all_passed and link_passed
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
