import argparse
import config
import json
import logging
import statistics
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

# what the model reads is what production sends: the persona, the system prompt, the stamp and the turn's tools, all imported
from core.conversation import TURN_TOOLS
from core.prompt import build_system_prompt, load_persona, stamp_time
from core.providers import PROVIDER_CONFIG
from tools.probe_models import _client, _create, classify_error

logger = logging.getLogger(__name__)

TIMEZONE = "Europe/Helsinki"
NOW = datetime(2026, 12, 2, 13, 0, tzinfo=ZoneInfo("UTC"))  # a Wednesday afternoon, local


def _case(text, language, kind, dates=None):
    return {"text": text, "language": language, "kind": kind, "dates": dates}


# invented, and never one of the description's own examples: the lot measures the description, not its echo
CASES = [
    _case("¿Cómo se llamaba la película que te recomendé hace unos días?", "es", "words"),
    _case("¿Qué te conté el lunes?", "es", "date", ("2026-11-30", "2026-11-30")),
    _case("Resúmeme lo que hablamos entre el 24 y el 26 de noviembre.", "es", "date", ("2026-11-24", "2026-11-26")),
    _case("¿Cuál es la capital de Australia?", "es", "other"),
    _case("Gracias, eso me sirve.", "es", "other"),
    _case("What was the dentist's address I gave you earlier this month?", "en", "words"),
    _case("What did we talk about on November 27?", "en", "date", ("2026-11-27", "2026-11-27")),
    _case("What did we discuss over the weekend?", "en", "date", ("2026-11-28", "2026-11-29")),
    _case("Translate 'good morning' into French.", "en", "other"),
    _case("Hi there!", "en", "other"),
]

NAMES = {"es": "Lucía", "en": "Sam"}


def turn_payload(case: dict) -> tuple[list[dict], list[dict]]:
    """The messages and tools a turn with no history sends for this case, built as production builds them."""
    system = build_system_prompt(
        load_persona(), (), language=case["language"], name=NAMES[case["language"]], timezone=TIMEZONE, now=NOW,
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": stamp_time(case["text"], NOW, TIMEZONE)},
    ]
    return messages, TURN_TOOLS


def _arguments(call) -> dict | None:
    try:
        arguments = json.loads(call.function.arguments or "{}")
    except (TypeError, ValueError):
        return None
    return arguments if isinstance(arguments, dict) else None


def judge(case: dict, calls: list) -> bool:
    """Whether the model's tool calls are what the case expects: the conversation searched, with the right words or days, or left alone."""
    searches = [_arguments(call) for call in calls if call.function.name == "search_conversation"]
    if case["kind"] == "other":
        return not searches
    for arguments in searches:
        if arguments is None:
            continue
        if case["kind"] == "words" and str(arguments.get("query") or "").strip():
            return True
        if case["kind"] == "date" and (arguments.get("from_date"), arguments.get("to_date")) == tuple(case["dates"]):
            return True
    return False


def describe(calls: list) -> str:
    """The calls in one line, for a miss."""
    return "; ".join(f"{call.function.name}({call.function.arguments})" for call in calls) or "no tool call"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Send a fixed lot of turns, each with the real system prompt and tools, and report whether the model searched its conversation when it should, with the right dates.",
    )
    parser.add_argument("provider", choices=sorted(PROVIDER_CONFIG))
    parser.add_argument("model", help="Model id as the provider spells it")
    parser.add_argument("--rounds", type=int, default=1, help="Calls per message (default 1)")
    parser.add_argument("--pause", type=float, default=0.0, help="Seconds between calls (default 0)")
    return parser


def main(argv=None) -> int:
    """Run the lot and print hits per kind, every miss with the calls it made, latency and tokens."""
    args = build_parser().parse_args(argv)
    client = _client(args.provider)
    role = config.AGENT_ROLES["general"]
    hits, misses, times, errors = {}, [], [], []
    tokens_in = tokens_out = 0
    for case in CASES:
        messages, tools = turn_payload(case)
        for _ in range(args.rounds):
            time.sleep(args.pause)
            started = time.monotonic()
            try:
                response = _create(
                    client, args.provider, model=args.model, messages=messages, tools=tools,
                    temperature=role.get("temperature"),
                )
            except Exception as error:
                errors.append(classify_error(error))
                continue
            times.append(time.monotonic() - started)
            if response.usage:
                tokens_in += response.usage.prompt_tokens
                tokens_out += response.usage.completion_tokens
            calls = response.choices[0].message.tool_calls or []
            key = (case["kind"], case["language"])
            right, seen = hits.get(key, (0, 0))
            hit = judge(case, calls)
            hits[key] = (right + hit, seen + 1)
            if not hit:
                misses.append(f"  [{case['kind']}/{case['language']}] {case['text']} → {describe(calls)}")

    print(f"{args.model}: {sum(seen for _, seen in hits.values())} answers, {len(errors)} errors ({', '.join(sorted(set(errors))) or '-'})\n")
    for (kind, language), (right, seen) in sorted(hits.items()):
        print(f"  {kind:<6} {language}  {right}/{seen}")
    if misses:
        print("\nmisses:\n" + "\n".join(misses))
    if times:
        print(f"\nlatency: median {statistics.median(times):.2f}s, worst {max(times):.2f}s")
    print(f"tokens: {tokens_in} in, {tokens_out} out")
    return 0 if hits else 1


if __name__ == "__main__":
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.exit(main())
