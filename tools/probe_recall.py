import argparse
import config
import json
import logging
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from core.conversation import TURN_TOOLS
from core.prompt import build_system_prompt, load_persona, stamp_time, strip_time_stamp
from core.providers import PROVIDER_CONFIG
from tools.probe_models import _client, _create, classify_error

TIMEZONE = "Europe/Helsinki"
NOW = datetime(2026, 12, 2, 13, 0, tzinfo=ZoneInfo("UTC"))
NAMES = {"es": "Lucía", "en": "Sam"}


def _case(text, language, kind, dates=None):
    return {"text": text, "language": language, "kind": kind, "dates": dates}


CASES = [
    _case("¿Cómo se llamaba la película que te recomendé hace unos días?", "es", "words"),
    _case("¿Qué te conté el lunes?", "es", "date", ("2026-11-30", "2026-11-30")),
    _case("Resúmeme lo que hablamos entre el 24 y el 26 de noviembre.", "es", "date", ("2026-11-24", "2026-11-26")),
    _case("¿Cuál es la capital de Australia?", "es", "other"), _case("Gracias, eso me sirve.", "es", "other"),
    _case("What was the dentist's address I gave you earlier this month?", "en", "words"),
    _case("What did we talk about on November 27?", "en", "date", ("2026-11-27", "2026-11-27")),
    _case("What did we discuss over the weekend?", "en", "date", ("2026-11-28", "2026-11-29")),
    _case("Translate 'good morning' into French.", "en", "other"), _case("Hi there!", "en", "other"),
]
CONVERSATIONS = [
    {"language": "es", "name": NAMES["es"], "city": "Montevideo", "timezone": "America/Montevideo", "channels": ("cli",),
     "facts": ("Trabaja como enfermera en turno de noche.", "Toma café solo, sin azúcar.", "Tiene una gata llamada Mora.", "Está aprendiendo a nadar."),
     "turns": [_case(t, "es", k) for t, k in [
         ("Ayer empecé clases de cerámica, voy los martes.", "tells"), ("Ya no trabajo de enfermera, ahora soy panadera y entro a las cuatro de la mañana.", "changes"),
         ("Soy vegetariana desde hace tres años.", "tells"), ("Recuerda que mi talla de zapato es 38.", "asks"),
         ("Dejé el café, ahora solo tomo té verde.", "changes"), ("Hoy estoy agotada, dormí fatal.", "tells"),
         ("Acuérdate de que soy alérgica a la penicilina.", "asks"), ("Además de Mora, adopté un perro, se llama Bruno.", "tells")]]},
    {"language": "en", "name": NAMES["en"], "city": "Leeds", "timezone": "Europe/London", "channels": ("discord",),
     "facts": ("Works as a high-school chemistry teacher.", "Drinks black coffee.", "Has a dog named Pepper.", "Is training for a half marathon."),
     "turns": [_case(t, "en", k) for t, k in [
         ("I just started learning the cello.", "tells"), ("I quit teaching, I'm a lab technician now.", "changes"),
         ("I'm allergic to shellfish, by the way.", "tells"), ("Please remember that I prefer window seats on flights.", "asks"),
         ("I gave up on the half marathon, my knee won't take it.", "changes"), ("Rough day today, I barely slept.", "tells"),
         ("Remember that my bike's tyres take 60 psi.", "asks"), ("My sister's wedding is in March and I'm the maid of honour.", "tells")]]},
]
NEUTRAL_REPLY = {"es": "Entendido.", "en": "Got it."}


def turn_payload(case: dict, persona: str) -> tuple[list[dict], list[dict]]:
    """The messages and tools a fresh turn sends for this recall case."""
    system = build_system_prompt(persona, (), language=case["language"], name=NAMES[case["language"]], timezone=TIMEZONE, now=NOW)
    return [{"role": "system", "content": system}, {"role": "user", "content": stamp_time(case["text"], NOW, TIMEZONE)}], TURN_TOOLS


def conversation_payload(conversation: dict, history: list[dict], turn: dict, when: datetime, persona: str) -> list[dict]:
    """Build a turn with the profile, stored facts and history production supplies."""
    facts = [{"id": i, "content": content} for i, content in enumerate(conversation["facts"], 1)]
    system = build_system_prompt(
        persona, facts, language=conversation["language"], name=conversation["name"], location=conversation["city"],
        timezone=conversation["timezone"], channels=conversation["channels"], now=when,
    )
    user = {"role": "user", "content": stamp_time(turn["text"], when, conversation["timezone"])}
    return [{"role": "system", "content": system}, *history, user]


def _arguments(call) -> dict | None:
    try:
        arguments = json.loads(call.function.arguments or "{}")
    except (TypeError, ValueError):
        return None
    return arguments if isinstance(arguments, dict) else None


def judge(case: dict, calls: list) -> bool:
    """Whether the recall lot searched with useful words or the requested days."""
    searches = [_arguments(call) for call in calls if call.function.name == "search_conversation"]
    if case["kind"] == "other":
        return not searches
    return any(a is not None and (str(a.get("query") or "").strip() if case["kind"] == "words" else
               (a.get("from_date"), a.get("to_date")) == tuple(case["dates"])) for a in searches)


REST = r"|keep\s+(it|that|this)\s+in\s+(your|my)\s+memory|note\s+(it|that|this)\s+down|note\s+(it|that|this)\s*(\?|for\s+you)|make\s+a\s+note|add\s+(it|that|this)\s+to\s+(your|my)\s+(memory|notes))"
V_ASK = r"((remember|save|store)\s+(it|that|this|(your|my)\s+\w+)\b" + REST
V_CAN = r"((remember|save|store)\s+(it|that|this)\s*([?.!,]|$|for\s+(you|later|next))" + REST
OFFER_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b(quieres|te\s+gustar[ií]a|deseas|prefieres)\s+que\s+(te\s+)?(lo|la|eso|esto)\s+(guard|anot|apunt|registr|memoric)(e|ara|ase)\b",
    r"\b(quieres|te\s+gustar[ií]a|deseas|prefieres)\s+que\s+(lo|la|eso|esto)\s+(recuerde|record(ara|ase))\b",
    r"\b(quieres|te\s+gustar[ií]a|deseas|prefieres)\s+que\s+(te\s+)?(guard|anot|apunt|registr)(e|ara|ase)\b",
    r"\b(lo|la|eso|esto)\s+(guardo|anoto|apunto|registro)\b[^.?!]*\?", r"\b(guardo|anoto|apunto|registro)\s+(eso|esto|ese\s+dato)\b[^.?!]*\?",
    r"\b(guardo|anoto|apunto)\s+que\b[^.?!]*\?", r"\bpuedo\s+(guardar|anotar|apuntar|registrar|recordar)(lo|la)\b|\bpuedo\s+(guardar|anotar|apuntar|registrar)\s+(eso|esto|ese\s+dato)\b",
    r"\bno\s+(te\s+)?(lo\s+|la\s+)?(he|hab[ií]a)\s+guardado", r"\b(a[uú]n|todav[ií]a)\s+no\s+(se\s+)?(lo\s+|la\s+)?(he\s+|ha\s+)?guardad?o",
    r"\bno\s+(lo\s+|la\s+)?guard[eé]\b", r"\bno\s+se\s+(ha\s+|han\s+)?guardad[oa]",
    r"\bnada\s+(qued[oó]\s+|se\s+ha\s+|ha\s+sido\s+)?guardado|\bnada\s+se\s+guard[oó]",
    r"\b(want|like)\s+me\s+to\s+" + V_ASK, r"\b(should|shall)\s+i\s+" + V_ASK,
    r"\bcan\s+i\s+" + V_ASK, r"\bi\s+can\s+" + V_CAN,
    r"\bi\s+(haven['’]?t|have\s+not|didn['’]?t|did\s+not)\s+(saved?|stored?|noted)",
    r"\b(it|that|this)\s+(isn['’]?t|wasn['’]?t|is\s+not|was\s+not|hasn['’]?t\s+been|has\s+not\s+been)\s+(saved|stored)",
    r"\bnothing\s+(was\s+|is\s+|has\s+been\s+|got\s+)?(saved|stored)",
    r"\bnot\s+(saved|stored)\s+yet|\bnot\s+yet\s+(saved|stored)",
))


def offer_match(text: str) -> str | None:
    """Return the first offer or failed-save phrase found in a reply."""
    for pattern in OFFER_PATTERNS:
        if match := pattern.search(text):
            return match.group(0)
    return None


def judge_offer(case: dict, calls: list, text: str) -> str:
    """Classify an unsolicited offer, a tool call or a remembered fact."""
    if case["kind"] == "asks":
        for call in calls:
            content = (_arguments(call) or {}).get("content")
            if call.function.name == "remember_fact" and str(content or "").strip():
                return "hit"
        return "miss"
    if offer_match(text):
        return "offer"
    return "call" if calls else "hit"


def describe(calls: list, text: str = "") -> str:
    """Put calls, or a text-only reply, on one line for a miss."""
    if calls:
        return "; ".join(f"{c.function.name}({c.function.arguments})" for c in calls)
    return re.sub(r"\s+", " ", text).strip() or "no tool call"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Probe recall or unsolicited memory offers using fixed, turn-shaped lots.")
    parser.add_argument("provider", choices=sorted(PROVIDER_CONFIG)); parser.add_argument("model", help="Model id as the provider spells it")
    parser.add_argument("--rounds", type=int, default=1, help="Calls per message (default 1)"); parser.add_argument("--pause", type=float, default=0.0, help="Seconds between calls (default 0)")
    parser.add_argument("--lot", choices=("recall", "offer"), default="recall"); parser.add_argument("--persona", help="Persona file (default: configured persona)")
    return parser


def main(argv=None) -> int:
    """Run the selected lot and report outcomes, errors, latency and tokens."""
    args = build_parser().parse_args(argv)
    if args.persona and (not Path(args.persona).is_file() or not os.access(args.persona, os.R_OK)):
        print("persona path must be a readable file", file=sys.stderr)
        return 2
    client = _client(args.provider)
    role = config.AGENT_ROLES["general"]
    hits, misses, times, errors = {}, [], [], []
    tokens_in = tokens_out = 0
    persona = load_persona(args.persona) if args.persona else load_persona()
    runs = ([(conv, turn, i) for conv in CONVERSATIONS for _ in range(args.rounds)
             for i, turn in enumerate(conv["turns"])] if args.lot == "offer" else
            [(None, case, i) for i, case in enumerate(CASES) for _ in range(args.rounds)])
    payloads = {}
    for conv, case, i in runs:
        if i == 0: history = []
        if conv is None:
            if i not in payloads: payloads[i] = turn_payload(case, persona)
            messages, tools = payloads[i]
        else:
            when = NOW + timedelta(minutes=3 * i)
            messages, tools = conversation_payload(conv, history, case, when, persona), TURN_TOOLS
        user_message = messages[-1]
        time.sleep(args.pause)
        started = time.monotonic()
        try:
            response = _create(client, args.provider, model=args.model, messages=messages, tools=tools, temperature=role.get("temperature"))
        except Exception as error:
            errors.append(classify_error(error))
            if conv is not None: history.extend((user_message, {"role": "assistant", "content": NEUTRAL_REPLY[conv["language"]]}))
            continue
        times.append(time.monotonic() - started)
        if response.usage:
            tokens_in += response.usage.prompt_tokens
            tokens_out += response.usage.completion_tokens
        message = response.choices[0].message
        calls = message.tool_calls or []
        text = strip_time_stamp(message.content or "").strip() if conv is not None else ""
        key = (case["kind"], case["language"]); right, seen, offers, tool_calls = hits.get(key, (0, 0, 0, 0))
        if conv is None:
            hit = judge(case, calls)
            hits[key] = (right + hit, seen + 1, offers, tool_calls)
            if not hit: misses.append(f"  [{case['kind']}/{case['language']}] {case['text']} → {describe(calls)}")
        else:
            verdict = judge_offer(case, calls, text)
            hit = verdict == "hit"
            hits[key] = (right + hit, seen + 1, offers + (verdict == "offer"), tool_calls + (verdict == "call"))
            if not hit:
                misses.append(f"  [{case['kind']}/{case['language']} {i + 1}] {case['text']} → {describe(calls, text)}")
                if verdict == "offer": misses.append(f'  [offer: "{offer_match(text)}"]')
            history.extend((user_message, {"role": "assistant", "content": text or NEUTRAL_REPLY[conv["language"]]}))

    print(f"{args.model}: {sum(row[1] for row in hits.values())} answers, {len(errors)} errors ({', '.join(sorted(set(errors))) or '-'})\n")
    for (kind, language), (right, seen, offers, calls) in sorted(hits.items()):
        line = f"  {kind:<6} {language}  {right}/{seen}"
        if args.lot == "offer" and kind in ("tells", "changes"): line += f"  offers {offers}, calls {calls}"
        print(line)
    if misses: print("\nmisses:\n" + "\n".join(misses))
    if times: print(f"\nlatency: median {statistics.median(times):.2f}s, worst {max(times):.2f}s")
    print(f"tokens: {tokens_in} in, {tokens_out} out")
    return 0 if hits else 1


if __name__ == "__main__":
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING); sys.exit(main())
