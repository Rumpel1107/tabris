# Goal — short-facts

> Roadmap item **35g**. Framing: `docs/35g/framing.md`, D24. Anything not known goes in as `[NEEDS CLARIFICATION: the question]`, never as a plausible guess. Nothing is written here until it was confirmed in conversation. Evidence is cited by its mechanism — a count, a date, a screen — never by quoting data.

## Story

As a daily Tabris user, I want what I tell it kept as short, separate facts, an old fact replaced only when I contradict it, so that what it knows about me stays correct and whole.

Source: feedback (the owner's use, D19; `docs/35t/framing.md`) · Status: unverified · Story and AC1–AC3 confirmed with the owner 2026-12-06 (A); the whole of item 35g in this one Goal, every question asked before building (owner, 2026-12-06).

- **AC1** — Given the facts "lives in Lisbon" / "vive en Lisboa" and "drinks coffee without sugar" / "toma café sin azúcar" (invented), when the user says "I moved to Porto" / "me mudé a Porto", then "lives in Lisbon" is retired (`retired_at`, the retirement's date) with a link to the new fact "lives in Porto" and the id of the message that said it; the coffee fact stays active with the same wording.
- **AC2** — Given any facts, when the user says something that contradicts none of them — "I started reading Dune" / "empecé a leer Dune" (invented) — then one short fact is added, and no fact is retired or rewritten.
- **AC3** — Given the user says "I finished Dune" / "terminé Dune" and days later "I finished Foundation" / "terminé Fundación" (invented), then two facts are active and neither replaces the other: a finished entry of a record (books, trips) is a fact, and so is a decision that closes a problem, kept to one line — after a long troubleshooting talk, "uses a wired connection for the console" / "usa conexión por cable para la consola" (invented) and not the diagnosis; a passing state — "is fixing the router right now" / "está arreglando el router ahora" (invented) — is not (question 4). The current instruction's "never split one fact" and "an event is not a fact" are not in the new wording.
- **AC4** — Given an active fact "has a dentist appointment on 2026-12-10" / "tiene cita con el odontólogo el 2026-12-10" (invented), when the user writes on 2026-12-11 in their own time zone, then Tabris asks whether to forget it, and retires it only on a yes, through the existing forget path (question 1). The expiry is the date after which the fact no longer holds, written by the distillation only when the fact carries one; a fact with none never expires. It is asked once: the time it was raised is stored, and a fact already raised is never raised again (question 10). Facts written before slice 3 carry no expiry and are never raised; the owner forgets those by hand.
- **AC5** — Given an active multi-subject fact "lives in Lisbon, drinks coffee without sugar" (invented), when the user says "I moved to Porto", then the fact is retired and its parts not contradicted — the coffee — are written again as short facts in the same distillation (question 2).
- **AC6** — Given the facts block the system prompt carries (`render_facts`, not `list_facts`' rendering) passes 12,000 characters in a turn, then the journal records the user's id and the block's size, never its content; below it, nothing is recorded (question 3).
- **AC7** — Given a message id the distillation names that is not among the turns it was shown, or a fact id it cites that was not among the facts shown, then that id is dropped and never stored, and the journal records how many were dropped, never content — a line that is new, today's filter dropping silently (constitution 1, no owner decision needed). A dropped message id leaves the retirement with its date and no message id; it never falls back to the batch's last message (question 8).
- **AC8** — Given the distillation's batch, then each user turn reaches the model with its id and its local time stamp, and the instruction carries today's date in the user's zone, so "next Tuesday" can be written as a date and a turn can be named.

## What it protects, and its check

No screen changes: the user sees only Tabris's replies on Discord or the CLI, AC4's question written by the turn's model. The check is a conversation in the real app, then the facts read with `tools/admin.py export`.

## New pieces

- **Retire on contradiction, with a link, date and source** — not solved in another product here. Done as Graphiti's invalidation (Apache-2.0: a date and the episode that invalidated the fact) and Mem0 v2's "names the ones it supersedes", in today's SQLite (D24).
- **The memory probe** — not new: it follows `tools/probe_freshness.py`, importing the instruction from `core/` so the probe measures what production runs.

## What its slices touch

Slices 1, 3 and 4 touch **data**; slice 3 also **undo**; slice 2 touches none.

### Data — a calculation of stored data

| What can fail | What the system detects | What the person sees | What the person can do | How the operator learns |
|---|---|---|---|---|
| The model cites a fact id it was not shown | The parser filters ids against the facts shown | Nothing; the fact stays | — | A new journal line with the count dropped, no content |
| The model names a message not among the turns shown | The parser filters it against the batch | Nothing; the retirement keeps its date and no message id | — | The same new journal line |
| A retirement with no new fact | The existing guard drops it (DEF-6, DEF-12) | Nothing; the fact stays | — | Existing journal line |
| A past-date check reads the wrong day | The date is a parsed `YYYY-MM-DD` compared in the user's time zone | Asked a day early or late | Answer no | Tests on generated dates and zones |
| The probe writes personal content into the repository | The report path is refused inside the repository | — | — | The probe exits non-zero |

### Undo — a choice hard to undo

| Chosen | Rejected | Why |
|---|---|---|
| A `fact_links(fact_id, related_fact_id, relation)` table, one row a relation | Columns on `facts` (`replaced_by`) | One retirement can have several successors (AC5), and it is D14's middle ground toward a graph (question 9) |
| The message link stored without a foreign key | A foreign key to `messages` | With foreign keys on, the 30-day purge (`DELETE FROM messages`) would fail; after 30 days the link points at nothing and the date stays |

## Questions answered

| # | Question | Answer |
|---|---|---|
| 1 | Expired facts: who notices, who retires | A — the date is captured at distillation as a parsed date; the code flags it once passed in the user's zone; the turn's model asks; retired only on a yes, through `forget_fact`. A clause in the system prompt, so a probe on `general` first (owner, 2026-12-06) |
| 2 | The long facts already active | A — a multi-subject fact retired by a contradiction has its other parts written again as short facts, in the same instruction (owner) |
| 3 | The size that flags search by meaning | Characters of the rendered facts block, 12,000, a journal line only (owner) |
| 4 | What deserves to be a fact | C — finished entries of a record and decisions that close a problem, one line; not passing states (owner) |
| 5 | Which models the probe compares | The three of `memory` — `deepseek-chat`, `gpt-6-luna`, `glm-5.2` — on both wordings; their order in the roster is then set by cost and by what each keeps (owner). Estimated 0.3–0.6 USD for both runs from the index of 2026-12-01; batch count not checked |
| 6 | Who reads the probe's private report | The agent and the owner; the report stays outside the repository, owner-only, and only counts enter it (owner, B) |
| 7 | The message that retired a fact, past 30 days | Its id only, no copy of its text; facts are never erased with messages — checked: the purge erases messages only (owner, A) |
| 8 | Which message is named | B — the model names the turn, checked against the turns shown: one message a day means a batch's last message can be days after the one that said it (owner) |
| 9 | Where the link between a retired fact and its successors lives | B — a `fact_links` table, one row a relation ("replaced by", "restated as"), D14's middle ground toward a graph; columns on `facts` rejected (owner, 2026-12-07) |
| 10 | AC4 after a "no" | A — asked once, that it was asked recorded, never asked again (owner, 2026-12-07) |
| 11 | A contradiction with nothing to replace it — "I no longer drink coffee" | A — written as a new fact, "no longer drinks coffee", which retires the old one; DEF-6's guard against a retirement with no successor stays (owner, 2026-12-07, told of DEF-6's twelve facts lost) |
| 12 | The cap, and how the probes are cut | 0.70 USD, the probes replaying 15 days instead of 30, every saving that keeps the value taken (owner, 2026-12-07): today's wording run on the production model only, as the baseline; the new wording on `deepseek-chat` first, the other two only if it does not fail outright; DeepSeek's calls off its peak hours (half price, outside 01–04 and 06–10 UTC on weekdays); the instruction first in every call so its prefix is cached; the `general` clause probed on the roster's first two links only, as CONTRIBUTING sets for a description change |

## Decided without the owner

- The instruction moves into `distillation_prompt(...)` in `core/memory_manager.py` unchanged first, so the probe imports what production runs.
- The probe reads a copy of the database by a path given on the command line, read-only; batches are not stored, so they are simulated from the messages' time stamps with production's rule — 15 exchanges, or 20 minutes since the last trigger at a new message — over the 30 days kept, from the facts active at the first message, rebuilt from `created_at` and `retired_at`. Slice 1 touches data because it reads personal data, though it writes none.
- A multi-subject fact retired under AC5 links to the new fact that contradicted it; the restated parts are new facts of their own (question 9 decides whether they are linked too).
- Carrying message ids into the distillation's history is slice 3's hardest part: today messages are saved after the history is appended and only the last turn's ids are kept. Its estimate carries that risk.
- `forget_fact` keeps retiring with no link; the operator check is `tools/admin.py export`, whose `SELECT *` carries new columns; slice 3 adds the user's `fact_links` rows to the export, a new table not being in it.
- Slice 1's baseline keeps today's instruction byte for byte, its order included, so it measures what production runs; question 12's "instruction first, for the cache" is slice 2's new wording. The probe does not enforce DeepSeek's off-peak hours: whoever runs it picks the time. Without `--run` it prints the expected cost and calls nothing.
- The private report holds the replayed wordings, outside the repository and owner-only; the agent reads it with the owner (question 6). Only counts enter the repository.
- The user's text stays fenced in the new instruction as in today's.
- Found while asking question 5: DeepSeek's pricing page no longer lists `deepseek-chat`, only `deepseek-flash`; production answered on 2026-12-05. Not checked whether it is an accepted old name — the workbench's key is refused. Item 57's daily catalog check owns it; it does not block this Goal, and the probe's run on it will say whether it still answers.
- Slice 1b, decided while building (2026-12-07): when a copy's turns close no batch, `--run` refuses before any call with exit 2 and one line on stderr, as slice 1's other refusals, and writes no report — a run that measured nothing must not read as a success (exit 0) or as a model failure (exit 1).

## Estimate

| Slices | Rounds expected | Money | Cap asked | Month to date | Clock time | Needed of the owner |
|---|---|---|---|---|---|---|
| 4 + 3t | ~7 building rounds (5 and 1–2 re-runs), 3 probe runs (both `memory` wordings, the `general` clause), 1 outside review of this page | 0.25–0.55 USD: rounds 0.10–0.20, `memory` probes 0.10–0.20, `general` probe 0.03–0.10, review 0.02–0.05 (question 12's cuts) | 0.70 USD (owner, 2026-12-07) | 4.84 of 15 (2026-12-06) | 2 sessions, tight | The backup copy's path on the homelab; reading the probe reports with the agent; the CLI checks; the deploy |

## Slices

| # | Slice | Covers | Touches | Test command | Exercised in the app by | Done | Real lines |
|---|---|---|---|---|---|---|---|
| 1 | Probe, reading and pricing: today's instruction moved unchanged into `distillation_prompt`, the screening into `screen_changes`; `tools/probe_memory.py` reads a copy opened `?mode=ro&immutable=1`, simulates the batches with `should_trigger_memory(now=)`, prints the expected cost and refuses bad input with exit 2; no call without `--run`. Code ~100, tests 8 ~120 | — (constitution 5's baseline) | data | `~/.venvs/tabris/bin/python -m pytest tests/test_probe_memory.py tests/test_memory_manager.py tests/test_memory_trigger.py -q` | `tools/probe_memory.py <copy> <user>` prints the batches and the expected cost, and nothing appears beside the copy | ✅ 2026-12-07 — on the local development database: `turns 15, batches 5, pending 0`, 0.0017 USD estimated, exit 0, nothing new beside it | code ~169, tests 200 |
| 1b | Probe, the run: `--run` replays the batches through the models on a scratch database, prints counts, writes the owner-only report outside the repository with no turn text in stdout, exits 1 when every call fails. Code ~55, tests 4 ~60 | — (constitution 5's baseline) | data | `~/.venvs/tabris/bin/python -m pytest tests/test_probe_memory.py -q` | One paid run on a readable copy of the homelab's backup, today's wording, `deepseek-chat` only, 15 days (question 12) | ✅ 2026-12-10 — the baseline run on the backup of 2026-12-10 (State, same date) | code ~95, tests ~133 |
| 2 | The new instruction and its parser, measured: `distillation_prompt(..., wording="short")` — one subject a fact, contradicted ids named, other parts restated, finished entries and closing decisions kept, a fact's date written as `YYYY-MM-DD`, the turn that said it named, turns given with ids and time stamps; `parse_distillation()` filters every id; the probe gains `--wording`. Production unchanged. Code ~135, tests 9 ~150 | AC1–AC3, AC5, AC7, AC8, and AC4's date capture (the instruction) | none | `~/.venvs/tabris/bin/python -m pytest tests/test_probe_memory.py tests/test_memory_manager.py -q` | A paid run of the new wording on `deepseek-chat`, then on the other two unless it fails outright, 15 days (question 12); the agent and the owner read the report, mark the cases a relation between facts would have answered (D24), and set the roster's order | 🔶 built 2026-12-10, one round 0.0342 USD, suite 1141; the paid run waits for 2b | code ~174, tests ~185 |
| 2b | Slice 2's edges, closed: `parse_distillation` stops at the first non-fact line after `NEW_FACTS:` (a later `RETIRE_IDS:` section no longer yields facts); `_shown_id` reads ids with `isdecimal()`, its unreachable `except` gone; the docstring of `distillation_prompt` made true; tests for the 13 breaks slice 2's build check found no test catching — caps at exactly their limit, repeated ids, lower-case keys, empty content and a leading `[n]`, EXPIRES only as `YYYY-MM-DD`, SAID limited to the batch's turns, message ids that are not positions, today's date from the batch's last turn across local midnight, a restated fact never retired when its replacement did not land. Production unchanged. Code ~3 net, tests 2 new + 4 extended ~47 | AC7, AC8 | none | `~/.venvs/tabris/bin/python -m pytest tests/test_probe_memory.py tests/test_memory_manager.py -q` | Taken with slice 2's paid run, which runs on this parser | ✅ 2026-12-10 — one round 0.0117 USD, suite 1163; slice 2's paid run ran on it | code ~3, tests ~55 |
| 3 | Production switch, with links: the `fact_links` table (question 9), and `expires_on` and `expiry_raised_at` on `facts` (questions 1 and 10), all additive; `fact_links` added to `tools/admin.py export`; a db function retiring with link, date and message; `analyze_memory` and `apply_memory_changes` on the new wording and parser; message ids carried into the distillation's history; CHANGELOG in both languages. Code ~120, tests ~270 with its sibling **3t** (tests alone, `--test-limit 400`) | AC1–AC3, AC5, AC7 | data, undo | `~/.venvs/tabris/bin/python -m pytest tests/test_memory_manager.py tests/test_db.py tests/test_conversation.py -q` | CLI: "me mudé a Porto", then `tools/admin.py export <id>` shows the retired row with its link, date and message id | ⬜ | |
| 3t | Slice 3's surplus tests, alone: a sibling slice of tests only, taken together with 3 in one `take` with `--test-limit 400`, its `--note` naming both, so no code of 3 reaches `main` without them. Tests ~70 | AC1–AC3, AC5, AC7 | data | `~/.venvs/tabris/bin/python -m pytest tests/test_memory_manager.py tests/test_db.py tests/test_conversation.py -q` | Taken with slice 3 | ⬜ | |
| 4 | Expired facts and the size line: facts whose `expires_on` has passed in the user's zone are flagged in the system prompt for the model to ask, once, `expiry_raised_at` set when flagged, after a probe of the clause on `general`; the facts block's size journalled past 12,000. Code ~90, tests 9 ~135 | AC4, AC6 | data | `~/.venvs/tabris/bin/python -m pytest tests/test_conversation.py tests/test_prompt.py tests/test_memory_manager.py -q` | CLI: a fact dated yesterday — Tabris asks whether to forget it; "sí" retires it | ⬜ | |

### Notes

Slice 1 goes first: if no model keeps short facts on any wording, the rest changes. Questions 1, 2, 4 and 8 shape slice 2's instruction, so all are answered before it. Estimated at two sessions, tight; past them the cut falls after slice 3, AC4 and AC6 moving to a next Goal.

## State

**State at the session's close, 2026-12-07.** Slices 1 and 1b built and taken; suite 1102. Spent 0.20 of 0.70: rounds 0.17 this session (two undone — a real name in a fixture, and tests checking `estimate` against itself; 1b once for two gaps a break showed), the outside review 0.03 before. Every new test was broken on purpose in a copy outside the repository and caught its break, but one (slice 1: removing the unknown-user check still exits 2, through "no active turns" — the message names another cause; the list does not assert it). The 1b builder rewrote this page's row and State once; that round was undone, and the next one left the page alone.

**Next session, first:** (1) the owner's question below; (2) the paid baseline run of slice 1b — `tools/probe_memory.py <copy> <user> --report <path outside the repo> --run --models deepseek:deepseek-chat`, 15 days — which needs a copy of Tabris's newest backup the session can read: the pulled folders are not readable by the owner's user; (3) slice 2's design (`slice-designer`, new).

**2026-12-10 — the owner's handle out of the tests** (owner, A): replaced by the invented name `Lena` in nine test files, about 110 lines rather than the ~10 estimated; slice 1's hash test recomputed. Suite 1102. The handle still appears in `README.md` and in older documents under `docs/`, outside this question.

**2026-12-10 — slice 1b's paid baseline run:** on the backup of 2026-12-10, the owner's user, 15 days, `deepseek:deepseek-chat` under today's wording: 50 turns, 21 batches, 0 errors, 0 rejected, 11 added, 4 retired, active facts 50 → 57, median added fact 224 characters. About 145,000 tokens in and 4,200 out, about 0.04 USD at DeepSeek's list price (the probe was given none); the Goal at about 0.24 of 0.70. The report sits outside the repository, owner-only. Next: slice 2's design.

**State at the session's close, 2026-12-10.** Slice 2 built and taken (one round, 0.0342 USD); its build check found 13 breaks no test caught, which became slice 2b (one round, 0.0117 USD), taken; suite 1163. Slice 2's paid run, same copy and user, 15 days, short wording — `deepseek-chat`: 13 added, 0 retired, 50 → 63, median 72 characters, 2 ids dropped; `gpt-6-luna`: 7 added, 0 retired, 50 → 57, median 92; `glm-5.2`: 5 added, 1 retired, 50 → 54, median 198. Under today's wording `deepseek-chat` added 11, retired 4, median 224. The two OpenRouter runs' cost was not measured (the probe is given no price); the Goal at about 0.29 of 0.70 before them. Reports outside the repository, owner-only, in the probe folder. **Decided without the owner:** slice 2's corrections made a slice of their own, 2b, since together they passed the 200 test lines a slice; three slice-2 tests renamed `test_guard_…`; a `|` inside a fact cuts it, and of two `SAID` the last wins. **Next session, first:** the owner and the agent read the three reports — which facts are short and right, what retiring nothing means (no contradiction in 15 days, or the rule not followed), the cases a relation between facts would have answered (D24) — and the owner sets the `memory` roster's order; then slice 2's ✅ and slice 3's design.
