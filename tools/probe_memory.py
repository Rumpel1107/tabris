import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import logging
import os
import sqlite3
import statistics
import sys
import tempfile
from zoneinfo import ZoneInfo

import config
from core.conversation import should_trigger_memory
from core.db import create_user, deactivate_fact, get_facts, init_db, save_fact
from core.memory_manager import apply_memory_changes, distillation_prompt, parse_distillation, screen_changes
from core.prompt import stamp_time
from tools.probe_models import _client, call_model, classify_error


def build_parser() -> argparse.ArgumentParser:
    """Build the command line for estimating a memory replay."""
    parser = argparse.ArgumentParser(
        description="Estimate production memory batches and replay cost from a database copy."
    )
    parser.add_argument("copy", help="Path to a database copy")
    parser.add_argument("user_id", type=int)
    parser.add_argument("--report", required=True, help="Path reserved for the replay report")
    parser.add_argument("--days", type=int, default=15)
    parser.add_argument(
        "--models", nargs="+",
        help="Model ids, optionally followed by =input/output USD per million tokens",
    )
    parser.add_argument("--run", action="store_true", help="Replay closed batches through the selected models")
    parser.add_argument("--wording", choices=("today", "short"), default="today")
    return parser


def read_copy(copy: str, user_id: int, days: int) -> tuple[dict, list[tuple[float, str, int, str]], list[dict]]:
    """Read one user's profile, replay turns with their replies, and facts from a database copy."""
    uri = Path(copy).resolve().as_uri() + "?mode=ro&immutable=1"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            profile_row = connection.execute(
                "SELECT name, location, timezone, language FROM users WHERE id=?", (user_id,)
            ).fetchone()
            if profile_row is None:
                raise ValueError("user was not found in the database copy")
            messages = connection.execute(
                "SELECT id, created_at, content FROM messages "
                "WHERE user_id=? AND role='user' AND is_active=1 ORDER BY created_at, id", (user_id,)
            ).fetchall()
            if not messages:
                raise ValueError("user has no active turns in the database copy")
            latest = datetime.strptime(messages[-1]["created_at"], "%Y-%m-%d %H:%M:%S")
            start = latest - timedelta(days=days)
            selected = [(stamp, row) for row in messages
                        if (stamp := datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S")) >= start]
            if not selected:
                raise ValueError("the selected window has no active turns")
            all_messages = connection.execute(
                "SELECT id, role, is_active, content FROM messages WHERE user_id=? ORDER BY created_at, id", (user_id,)
            ).fetchall()
            replies: dict[int, str] = {}
            current_turn: int | None = None
            for row in all_messages:
                if row["role"] == "user":
                    current_turn = row["id"] if row["is_active"] else None
                elif row["role"] == "assistant" and row["is_active"] and current_turn is not None:
                    replies[current_turn] = row["content"]
                    current_turn = None
            first_time = selected[0][0]
            turns = [(stamp.replace(tzinfo=timezone.utc).timestamp(), row["content"], row["id"], replies.get(row["id"], ""))
                     for stamp, row in selected]
            facts = [dict(row) for row in connection.execute(
                "SELECT id, content FROM facts WHERE user_id=? AND created_at<? "
                "AND ((is_active=1 AND retired_at IS NULL) OR retired_at>=?) ORDER BY created_at, id",
                (user_id, first_time.strftime("%Y-%m-%d %H:%M:%S"), first_time.strftime("%Y-%m-%d %H:%M:%S")))]
            return dict(profile_row), turns, facts
    except sqlite3.DatabaseError as error:
        raise ValueError(f"cannot read database copy ({error})") from error


def batches(stamps: list[float]) -> tuple[list[list[int]], list[int]]:
    """Return production's closed memory batches and the pending tail as turn indexes."""
    closed, pending = [], []
    count, last = 0, stamps[0] if stamps else 0
    for index, stamp in enumerate(stamps):
        count += 1
        pending.append(index)
        if should_trigger_memory(count, last, now=stamp):
            closed.append(pending)
            pending = []
            count, last = 0, stamp
    return closed, pending


def estimate(prompts: list[str], price: tuple[float, float] | None) -> tuple[int, int, float | None]:
    """Estimate prompt and response tokens and their price."""
    tokens_in = sum(len(prompt) for prompt in prompts) // 4
    tokens_out = 200 * len(prompts)
    cost = None if price is None else (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000
    return tokens_in, tokens_out, cost


def _prompt(wording: str, turns: list[tuple[float, str, int, str]], indexes: list[int],
            facts: list[dict], profile: dict) -> str:
    """Build the exact prompt a replay batch will send."""
    if wording == "short":
        zone = profile["timezone"]
        user_turns = [(turns[i][2], stamp_time(turns[i][1], datetime.fromtimestamp(turns[i][0], timezone.utc), zone))
                      for i in indexes]
        today = datetime.fromtimestamp(turns[indexes[-1]][0], timezone.utc).astimezone(ZoneInfo(zone)).date()
        replies = {turns[i][2]: turns[i][3] for i in indexes}
        return distillation_prompt(user_turns, facts, profile, profile["language"], wording=wording, today=today,
                                   replies=replies)
    return distillation_prompt([turns[i][1] for i in indexes], facts, profile, profile["language"])


def _models(values: list[str] | None) -> list[tuple[str, tuple[float, float] | None]]:
    if values is None:
        link = config.MODELS["memory"][0]
        model_id = f"{link['provider']}:{link['model']}" if link["provider"] != "openrouter" else link["model"]
        return [(model_id, None)]
    result = []
    for value in values:
        model_id, separator, raw_price = value.partition("=")
        if config.model_link(model_id) is None:
            raise ValueError(f"unknown model id: {model_id}")
        price = None
        if separator:
            try:
                parts = raw_price.split("/")
                if len(parts) != 2:
                    raise ValueError
                price = (float(parts[0]), float(parts[1]))
            except ValueError as error:
                raise ValueError(f"invalid price for {model_id}; expected IN/OUT") from error
        result.append((model_id, price))
    return result


def replay(
    provider: str,
    model: str,
    profile: dict,
    start_facts: list[dict],
    turns: list[tuple[float, str, int, str]],
    closed: list[list[int]],
    wording: str = "today",
) -> dict:
    """Replay each closed batch in an isolated database and return counts and wordings."""
    with tempfile.TemporaryDirectory() as directory:
        scratch = str(Path(directory) / "replay.db")
        init_db(scratch)
        user_id = create_user(scratch, profile["name"], profile["language"], profile["location"], profile["timezone"])
        for fact in start_facts:
            save_fact(scratch, user_id, fact["content"])
        client = _client(provider)
        records, kinds, added_wordings = [], set(), []
        errors = rejected = retired_count = dropped = 0
        for indexes in closed:
            facts = get_facts(scratch, user_id)
            before = [fact["content"] for fact in facts]
            added, retired = [], []
            links = []
            prompt = _prompt(wording, turns, indexes, facts, profile)
            try:
                _, answer = call_model(client, provider, model, [{"role": "user", "content": prompt}],
                                       temperature=config.AGENT_ROLES["memory"]["temperature"])
            except Exception as error:
                errors += 1
                kinds.add(classify_error(error))
            else:
                if wording == "short":
                    changes = parse_distillation(answer, {fact["id"] for fact in facts}, {turns[i][2] for i in indexes})
                    rejected += changes.rejected
                    dropped += changes.dropped
                    shown = {fact["id"]: fact["content"] for fact in facts}
                    said_times = {turns[i][2]: datetime.fromtimestamp(turns[i][0], timezone.utc)
                                  .astimezone(ZoneInfo(profile["timezone"]))
                                  .strftime("%Y-%m-%d %H:%M") for i in indexes}
                    for fact in changes.facts:
                        try:
                            save_fact(scratch, user_id, fact.content)
                        except sqlite3.IntegrityError:
                            continue
                        for fact_id in fact.replaces:
                            deactivate_fact(scratch, user_id, fact_id)
                        links.append({
                            "content": fact.content,
                            "said": said_times.get(fact.message_id, "-"),
                            "replaces": [shown[fid] for fid in fact.replaces],
                            "restates": [shown[fid] for fid in fact.restates],
                            "expires": fact.expires_on.isoformat() if fact.expires_on else "-",
                        })
                else:
                    changes = screen_changes(answer, facts, user_id)
                    rejected += changes.rejected
                    if not changes.is_empty:
                        apply_memory_changes(scratch, user_id, changes)
                after = [fact["content"] for fact in get_facts(scratch, user_id)]
                added = [fact for fact in after if fact not in before]
                retired = [fact for fact in before if fact not in after]
                added_wordings.extend(added)
                retired_count += len(retired)
            records.append({
                "first": turns[indexes[0]][0], "last": turns[indexes[-1]][0],
                "turns": len(indexes), "added": added, "retired": retired,
                "links": links if wording == "short" else [],
            })
        active = [fact["content"] for fact in get_facts(scratch, user_id)]
        return {
            "errors": errors, "kinds": kinds, "rejected": rejected, "dropped": dropped,
            "added": len(added_wordings), "retired": retired_count,
            "start": len(start_facts), "end": len(active),
            "median": int(statistics.median(map(len, added_wordings))) if added_wordings else 0,
            "batches": records, "active": active,
        }


def _write_report(path: str, reports: list[tuple[str, dict]]) -> None:
    """Write replay results to an owner-only report file."""
    lines = []
    for model_id, result in reports:
        lines.append(f"## {model_id}")
        for batch in result["batches"]:
            first, last = (
                datetime.fromtimestamp(batch[key], timezone.utc).strftime("%Y-%m-%d %H:%M")
                for key in ("first", "last")
            )
            lines.append(f"- {first} → {last}, {batch['turns']} turns")
            lines.extend([
                *(f"  + {fact}" for fact in batch["added"]),
                *(f"  - {fact}" for fact in batch["retired"]),
            ])
            for link in batch.get("links", []):
                lines.append(f"  > {link['content']} | said {link['said']} | replaces: {'; '.join(link['replaces']) or '-'} | restates: {'; '.join(link['restates']) or '-'} | expires: {link['expires']}")
        lines.extend(["Active at the end:", *(f"- {fact}" for fact in result["active"]), ""])
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as report:
        report.write("\n".join(lines))


def main(argv=None) -> int:
    """Print the batches and estimated replay cost without calling a model."""
    args = build_parser().parse_args(argv)
    if Path(args.report).resolve().is_relative_to(Path(config.BASE_DIR).resolve()):
        print("report path must be outside the repository", file=sys.stderr)
        return 2
    try:
        models = _models(args.models)
        profile, turns, facts = read_copy(args.copy, args.user_id, args.days)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    closed, pending = batches([turn[0] for turn in turns])
    prompts = [_prompt(args.wording, turns, indexes, facts, profile) for indexes in closed]
    print(f"turns {len(turns)}, batches {len(closed)}, pending {len(pending)}")
    for model_id, price in models:
        tokens_in, tokens_out, cost = estimate(prompts, price)
        price_text = f"{cost:.4f} USD" if cost is not None else "price not given"
        print(f"{model_id}: {len(closed)} calls, ~{tokens_in} tokens in, ~{tokens_out} out, {price_text}")
    if args.run:
        if not closed:
            print("no closed batches to replay", file=sys.stderr)
            return 2
        reports, answered = [], False
        for model_id, _ in models:
            link = config.model_link(model_id)
            result = replay(link["provider"], link["model"], profile, facts, turns, closed, args.wording)
            answered |= result["errors"] < len(closed)
            kinds = ", ".join(sorted(result["kinds"])) or "-"
            line = (
                f"{model_id}: batches {len(closed)}, errors {result['errors']} ({kinds}), "
                f"rejected {result['rejected']}, added {result['added']}, "
                f"retired {result['retired']}, facts {result['start']} -> {result['end']}, "
                f"median added {result['median']} chars"
            )
            print(f"{line}, dropped {result['dropped']}" if args.wording == "short" else line)
            reports.append((model_id, result))
        _write_report(args.report, reports)
        return 0 if answered else 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=config.LOG_LEVEL)
    sys.exit(main())
