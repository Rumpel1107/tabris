import argparse, json, os, sys, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from core.conversation import TURN_TOOLS
from core.prompt import build_system_prompt, load_persona, stamp_time
from core.schedule import DAY_NAMES, SCHEDULE_TASK_TOOL
from tools.probe_models import _client, _create, classify_error
from tools.probe_recall import _arguments, describe

TIMEZONE = "America/Lima"
NOW = datetime(2026, 12, 16, 13, 0, tzinfo=ZoneInfo("UTC"))
CASE_NOW = datetime(2026, 12, 16, 7, 0, tzinfo=ZoneInfo(TIMEZONE))
NAMES = {"es": "Valeria", "en": "Tom"}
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


def judge(case: dict, calls: list) -> bool:
    """Check that exactly one reminder call carries the case's expected arguments."""
    try:
        reminders = [call for call in calls if call.function.name == "schedule_task"]
        if len(reminders) != 1:
            return False
        arguments = _arguments(reminders[0])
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
    return True


def links() -> list[dict]:
    """Return the first two models in the general role's configured order."""
    return config.AGENT_ROLES["general"]["providers"][:2]


def build_parser() -> argparse.ArgumentParser:
    """Build the command line parser."""
    parser = argparse.ArgumentParser(description="Probe reminder tool calls on fixed, turn-shaped cases.")
    parser.add_argument("--tool-file", help="Candidate schedule_task tool definition in JSON")
    parser.add_argument("--pause", type=float, default=0, help="Seconds to wait before each call")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run each reminder case three times on the first two general models."""
    args = build_parser().parse_args(argv)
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
    for link in links():
        provider, model = link["provider"], link["model"]
        client = _client(provider)
        print(f"{provider}:{model} — {args.tool_file if args.tool_file is not None else 'current'}")
        tokens_in = tokens_out = 0
        link_passed = True
        for index, case in enumerate(CASES, 1):
            passed, failures = 0, []
            for _ in range(RUNS):
                time.sleep(args.pause)
                try:
                    response = _create(client, provider, model=model, messages=turn_payload(case, persona),
                                       tools=turn_tools(tool), temperature=role.get("temperature"))
                except Exception as error:
                    failures.append(f"  error [{index}/{case['language']}] {classify_error(error)}")
                    continue
                if response.usage:
                    tokens_in += response.usage.prompt_tokens or 0
                    tokens_out += response.usage.completion_tokens or 0
                calls = response.choices[0].message.tool_calls or []
                if judge(case, calls):
                    passed += 1
                else:
                    failures.append(f"  miss [{index}/{case['language']}] → {describe(calls)}")
            print(f"  [{index}/{case['language']}] {passed}/{RUNS}")
            for failure in failures: print(failure)
            link_passed = link_passed and passed == RUNS
        print(f"tokens: {tokens_in} in, {tokens_out} out")
        print(f"passes: {'yes' if link_passed else 'no'}")
        all_passed = all_passed and link_passed
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
