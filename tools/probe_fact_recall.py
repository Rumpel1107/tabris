import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import sqlite3
import statistics
import sys

import config
from core.embeddings import post_embeddings
from core.fact_select import meaning_ranking, words_ranking
from core.prompt import render_facts
from tools.probe_memory import report_path_error, write_owner_only

KS = (10, 20, 30)
FACTS_FUSION_K = 60
BAD_CASES = "cases file is not a list of cases with a message and expected fact ids"
CANDIDATES = ("baai/bge-m3", "intfloat/multilingual-e5-large", "openai/text-embedding-3-small")
CHECK_TEXT = "Probe sentence / frase de prueba"
PREFIXES = {"intfloat/multilingual-e5-large": ("query: ", "passage: ")}


def fuse(rankings: list[list[int]], k: int | None = None) -> list[int]:
    """Fuse ranked ids with reciprocal rank scores."""
    fusion_k = FACTS_FUSION_K if k is None else k
    scores = {}
    for ranking in rankings:
        seen = set()
        for rank, fact_id in enumerate(ranking, start=1):
            if fact_id not in seen:
                scores[fact_id] = scores.get(fact_id, 0.0) + 1 / (fusion_k + rank)
                seen.add(fact_id)
    return sorted(scores, key=lambda fact_id: (scores[fact_id], fact_id), reverse=True)


def build_parser() -> argparse.ArgumentParser:
    """Build the command line for measuring fact recall."""
    parser = argparse.ArgumentParser(description="Measure word-based fact recall from a database copy.")
    parser.add_argument("copy", help="Path to a database copy")
    parser.add_argument("user_id", type=int)
    parser.add_argument("cases", help="Path to cases kept outside the repository")
    parser.add_argument("--report", help="Path of the owner-only report, outside the repository; required with --run")
    parser.add_argument("--models", nargs="+", default=CANDIDATES, metavar="ID")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--run", action="store_true", help="Make embedding calls; requires --report")
    return parser


def _refusal(args: argparse.Namespace) -> str | None:
    """Return a command-line refusal before reading either input."""
    if args.report is not None:
        error = report_path_error(args.report)
        if error:
            return error
        report = Path(args.report).resolve()
        if report in (Path(args.copy).resolve(), Path(args.cases).resolve()):
            return "--report must not be the copy or the cases file"
    if args.run and args.report is None:
        return "--run needs --report, a path outside the repository"
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        return "--timeout must be above 0"
    for model in args.models:
        if ":" in model:
            return f"model ids are OpenRouter ids, without a provider prefix: {model}"
    if Path(args.copy).resolve().is_relative_to(Path(config.BASE_DIR).resolve()):
        return "database copy must be outside the repository"
    if Path(args.cases).resolve().is_relative_to(Path(config.BASE_DIR).resolve()):
        return "cases file must be outside the repository"
    return None


def read_facts(copy: str, user_id: int) -> list[dict]:
    """Read one user's active facts from a database copy without writing to it."""
    uri = Path(copy).resolve().as_uri() + "?mode=ro&immutable=1"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            if connection.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone() is None:
                raise ValueError("user was not found in the database copy")
            facts = [dict(row) for row in connection.execute(
                "SELECT id, content FROM facts WHERE user_id=? AND is_active=1 ORDER BY created_at, id",
                (user_id,),
            )]
            if not facts:
                raise ValueError("user has no active facts in the database copy")
            return facts
    except sqlite3.DatabaseError as error:
        raise ValueError(f"cannot read database copy ({error})") from error


def load_cases(path: str, fact_ids: set[int]) -> list[dict]:
    """Load and validate cases, returning joined queries and expected fact ids."""
    try:
        items = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(BAD_CASES) from error
    if not isinstance(items, list) or not items:
        raise ValueError(BAD_CASES)
    cases = []
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get("message"), str)
                or not item["message"].strip()
                or ("previous" in item and not isinstance(item["previous"], str))):
            raise ValueError(BAD_CASES)
        expected = item.get("expected")
        if (not isinstance(expected, list) or not expected
                or any(not isinstance(fact_id, int) or isinstance(fact_id, bool) for fact_id in expected)
                or len(set(expected)) != len(expected)):
            raise ValueError(BAD_CASES)
        previous = item.get("previous", "")
        cases.append({"query": f"{previous}\n{item['message']}" if previous else item["message"],
                      "expected": expected})
    for number, case in enumerate(cases, start=1):
        for fact_id in case["expected"]:
            if fact_id not in fact_ids:
                raise ValueError(f"case {number}: fact {fact_id} is not an active fact of this user")
    return cases


def figures(name: str, rankings: list[list[int]], cases: list[dict], facts: list[dict]) -> tuple[str, list[str]]:
    """Calculate recall and rendered block sizes for one ranking method."""
    expected_count = sum(len(case["expected"]) for case in cases)
    report_lines, blocks, recalls = [], {}, {}
    for k in KS:
        sizes, found = [], 0
        for ranking, case in zip(rankings, cases):
            selected_ids = set(ranking[:k])
            found += sum(fact_id in selected_ids for fact_id in case["expected"])
            selected = [fact for fact in facts if fact["id"] in selected_ids]
            sizes.append(len(render_facts(selected, "en")) if selected else 0)
        median, maximum = int(statistics.median(sizes)), max(sizes)
        blocks[k] = (median, maximum)
        recalls[k] = round(100 * found / expected_count)
        report_lines.append(f"{name}: block@{k} median {median} max {maximum}")
    median, maximum = blocks[30]
    terminal = (f"{name}: recall@10 {recalls[10]}%, recall@20 {recalls[20]}%, "
                f"recall@30 {recalls[30]}%, block@30 median {median} max {maximum}")
    return terminal, report_lines


def missed_lines(name: str, rankings: list[list[int]], cases: list[dict], facts: list[dict]) -> list[str]:
    """Return expected facts missing from the first 30 ranks."""
    lines = []
    for number, (ranking, case) in enumerate(zip(rankings, cases), start=1):
        for fact_id in case["expected"]:
            if fact_id not in ranking[:30]:
                content = " ".join(next(fact["content"] for fact in facts if fact["id"] == fact_id).splitlines())
                lines.append(f"{name}: case {number} missed [{fact_id}] {content}")
    return lines


def _check(model: str, timeout: float) -> str | None:
    """Return a skip reason unless OpenRouter proves it honours preferences."""
    first, error, _ = post_embeddings(model, [CHECK_TEXT], timeout, config.OPENROUTER_PREFERENCES)
    if error:
        return f"preferences error ({error})" if error in ("shape", "timeout") or not error.isdigit() else f"preferences refused ({error})"
    _, error, _ = post_embeddings(model, [CHECK_TEXT], timeout, {"only": ["no-such-provider"], "allow_fallbacks": False})
    if error is None or error == "timeout" or not error.isdigit() or not 400 <= int(error) < 500:
        return "preferences ignored"
    return None


def _measure(model: str, facts: list[dict], cases: list[dict], words: list[list[int]], timeout: float):
    """Embed one model's facts and queries, returning figures and call measurements."""
    query_prefix, fact_prefix = PREFIXES.get(model, ("", ""))
    errors, query_waits, batch_waits = [], [], []
    fact_vectors = {}
    for start in range(0, len(facts), config.EMBED_BATCH):
        group = facts[start:start + config.EMBED_BATCH]
        vectors, error, elapsed = post_embeddings(model, [fact_prefix + f["content"] for f in group], timeout, config.OPENROUTER_PREFERENCES)
        batch_waits.append(elapsed)
        if error:
            errors.append(error)
        else:
            fact_vectors.update({f["id"]: vector for f, vector in zip(group, vectors)})
    queries = []
    for case in cases:
        vectors, error, elapsed = post_embeddings(model, [query_prefix + case["query"]], timeout, config.OPENROUTER_PREFERENCES)
        query_waits.append(elapsed)
        if error:
            errors.append(error)
            queries.append(None)
        else:
            queries.append(vectors[0])
    all_vectors = list(fact_vectors.values()) + [vector for vector in queries if vector is not None]
    if all_vectors and any(len(vector) != len(all_vectors[0]) for vector in all_vectors):
        return None, f"{model}: vectors of unequal length, skipped"
    meanings = [meaning_ranking(vector, fact_vectors) if vector is not None else [] for vector in queries]
    fused = [fuse([word, meaning]) for word, meaning in zip(words, meanings)]
    kinds = ", ".join(sorted(set(errors))) or "-"
    median = f"{statistics.median(query_waits):.2f}s" if query_waits else "-"
    maximum = f"{max(query_waits):.2f}s" if query_waits else "-"
    batch_max = f"{max(batch_waits):.2f}s" if batch_waits else "-"
    line = (f"{model}: honoured, errors {len(errors)} ({kinds}), wait query median {median} max {maximum}, "
            f"wait batch max {batch_max}")
    return (line, meanings, fused, bool(any(vector is not None for vector in queries))), None


def main(argv: list[str] | None = None) -> int:
    """Measure word-based recall and optionally write the detailed report."""
    args = build_parser().parse_args(argv)
    refusal = _refusal(args)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    try:
        facts = read_facts(args.copy, args.user_id)
        cases = load_cases(args.cases, {fact["id"] for fact in facts})
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    if args.run and not config.OPENROUTER_API_KEY:
        print("OPENROUTER_API_KEY is not set", file=sys.stderr)
        return 2
    rankings = [words_ranking(case["query"], facts) for case in cases]
    summary = f"facts {len(facts)}, cases {len(cases)}, block {len(render_facts(facts, 'en'))} chars"
    method, details = figures("words", rankings, cases, facts)
    print(summary)
    print(method)
    report_lines = [summary, method, *details, *missed_lines("words", rankings, cases, facts)]
    if args.run:
        answered = False
        for model in args.models:
            refusal = _check(model, args.timeout)
            if refusal:
                line = f"{model}: {refusal}, skipped"
                print(line)
                report_lines.append(line)
                continue
            result, skipped = _measure(model, facts, cases, rankings, args.timeout)
            if skipped:
                print(skipped)
                report_lines.append(skipped)
                continue
            line, meanings, fused, model_answered = result
            answered |= model_answered
            print(line)
            report_lines.append(line)
            for name, model_rankings in ((model, meanings), (f"fused {model}", fused)):
                terminal, detail = figures(name, model_rankings, cases, facts)
                print(terminal)
                report_lines.extend([terminal, *detail, *missed_lines(name, model_rankings, cases, facts)])
        if args.report is not None:
            write_owner_only(args.report, "\n".join(report_lines))
        return 0 if answered else 1
    tokens = (sum(len(fact["content"]) for fact in facts) + sum(len(case["query"]) for case in cases)) // 4
    for model in args.models:
        line = f"{model}: ~{tokens} tokens"
        print(line)
        report_lines.append(line)
    if args.report is not None:
        write_owner_only(args.report, "\n".join(report_lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
