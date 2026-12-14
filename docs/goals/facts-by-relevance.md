# Goal — facts by relevance (item 66)

## Story

As a daily Tabris user with hundreds of facts stored, I want each turn to carry only the facts that bear on what I just said, so that the answer uses what it knows about me without dragging the whole list into every call.

Source: measurement — the facts block measured 27,165 characters a turn in service, past MEM-5's 12,000, D14's trigger for embeddings-RAG over `facts` (`docs/log.md`, 2026-12-13 to 2026-12-14) · Status: unverified (whether answers lose a needed fact is what slice 1 measures)

- **AC1** — Given a user's active facts, among 200 unrelated invented ones, include "is vegetarian" / "es vegetariano", when the user asks "what could I cook tonight?" / "¿qué cocino esta noche?", then the system prompt carries "is vegetarian", and the facts it carries are at most `FACTS_TURN_MAX_CHARS` characters.
- **AC2** — Given the fact "has a dog named Toby" / "tiene un perro llamado Toby" (invented) among 200 others, when the user writes "Toby is sick" / "Toby está enfermo", when the meaning search is unavailable, then that fact is carried: a word of the message found in a fact selects it.
- **AC3** — Given facts saved in the last turns, then the `FACTS_TURN_RECENT` most recently created active facts are always carried, whatever the message says.
- **AC4** — Given a user whose whole facts block fits in `FACTS_TURN_MAX_CHARS`, then every active fact is carried, in today's order, and no outside call is made to choose them.
- **AC5** — Given a user with more facts than the turn carries, when they ask "what do you remember about me?" / "¿qué recuerdas de mí?", then `list_facts` places every active fact and instruction, not the turn's selection (guard; item 35h, D25).
- **AC6** — Given the user asks to forget a fact the turn did not carry, then `forget_fact` acts only on a fact this turn carried or a `list_facts` answer in the history showed, and refuses any other id with today's result (constitution 1; review, 2026-12-14) — the model reaches every fact through `list_facts`.
- **AC7** — Given the meaning search refuses, stays silent or passes its wait, or an active fact lacks a usable vector of the configured model (kind `incomplete`), then the turn is answered with the facts chosen by words and recency (AC2, AC3) within its bound, and the journal records the fallback, never content.
- **AC8** — Given any turn of a user with facts, then the journal records how many facts were carried of how many active and the block's size, never content; the line past 12,000 (MEM-5) now measures the block carried. Replaces MEM-5.
- **AC9** — Given users A and B both have facts, then A's turn never selects, nor compares against, B's facts or B's stored vectors; erasing A's account erases A's vectors with A's facts.
- **AC10** — Given a fact just saved by the distillation, then its vector is written without the user waiting for it, and until it exists the fact is reachable by recency (AC3); its vector is written at a later turn.
- **AC11** — Given a retired fact (`is_active = 0`), then it is never carried, its vector notwithstanding.

## What it protects, and its check

Nothing a person sees is added, moved or removed: the reply's wording changes only by which facts the model holds. Check: the probe of slice 1 on a copy of the production database (recall of the expected facts by each method, the block's size); then, in service, the journal line of AC8 and the owner's use.

## New pieces

- **Choosing facts per turn** — not solved in another product here. Others: mem0 (Apache-2.0) scores semantic similarity and BM25 together, `top_k` 20, threshold 0.1 (`mem0/memory/main.py`); Open WebUI queries its vector store for k=16 and bounds the block at 2,000 characters by default (`backend/open_webui/utils/memory.py`); Letta keeps a small core block always in context and leaves the rest to a search tool the agent calls. Done by meaning alone, words its fallback — mem0's fusion measured 10 points below at 10 — with Open WebUI's character bound, idea only: mem0's code needs its vector store and spaCy, neither here.
- **Words score** — reuses `normalise` and `query_words` of `core/recall.py` (SRCH-3's normalisation), scored by rarity across the user's facts; computed in memory over the active facts each turn, no stored index.
- **Vectors** — an `embed` role in `models.toml`, called through OpenRouter's `/embeddings` with `core/deadline.py`'s bound; vectors in a new table, compared in plain Python (no new dependency at ~600 facts; revisited past 5,000).

## What its slices touch

### Access — data from outside, access or security

| Boundary | What enters | What someone does on purpose | What stops it | AC |
|---|---|---|---|---|
| Selection query | `user_id` from the session | a turn of A reaching B's facts or vectors | every read of `facts` and `fact_vectors` filters on `user_id`; the vectors join `facts` on id and user | AC9 |
| The embedding provider | the user's message and each fact's text | the provider keeps them | OpenRouter's `config.OPENROUTER_PREFERENCES` on the call; slice 1 checks `/embeddings` honours it, and a local model replaces it if not (question 1) | AC9 |
| Fact text into the prompt | a fact distilled from a user's words | an order planted in a fact, now chosen for relevance | unchanged: `_one_line` as today; selection adds no path a fact did not have | — |

### Data — a calculation of money or of stored data

| What can fail | What the system detects | What the person sees | What the person can do | How the operator learns |
|---|---|---|---|---|
| A needed fact is not carried | nothing at the turn | an answer that ignores something they told it | say it again; ask "what do you remember" | the probe's recall figure; the owner's use |
| A vector belongs to the old wording | none: facts are never edited, a change is a new row (constitution 8) | — | — | — |
| Vectors of two models mixed | the row keeps its `model`; only rows of the configured model are compared | — | — | a fact with no vector for the model counts as missing (AC10) |

### Service — a new outside service

| Service | Refusing | Silent | Never finishing | Wait allowed | When the outcome is unknown |
|---|---|---|---|---|---|
| OpenRouter `/embeddings` | words and recency (AC7) | same | cut by `core/deadline.py` | 4 s — the probe's query wait median 0.40 s, batch max 1.29 s | a vector not written is written at a later turn: repeating it is safe |

### Undo — a choice hard to undo

| Chosen | Rejected | Why |
|---|---|---|
| One embedding model at a time; on its failure the turn falls through to words and recency | An ordered list of embedding models (constitution 3's shape) | vectors of two models are not comparable: a second model would need every fact's vector of its own, paid and stored twice for a fallback words already give |

## Questions answered

| # | Question | Answer |
|---|---|---|
| 1 | `[datos]` Where each fact becomes a vector: OpenRouter, a local model, or words only | A — an embedding model through OpenRouter, if slice 1 shows `/embeddings` honours the no-data-collection preference; a local model if not (owner, 2026-12-14) |
| 2 | `[datos]` Whether the vectors are stored, a new table, or made again every turn | A — stored in a new table, erased with the account, left out of the export, rebuildable (owner, 2026-12-14) |
| 3 | `[pantalla]` The changelog line, in both languages | A — "Tabris now brings into each conversation only what it knows about you that relates to what you say." / "Tabris ahora trae a cada conversación solo lo que sabe de ti que tiene que ver con lo que dices." (owner, 2026-12-14) |

## Decided without the owner

- Bounds — superseded by the probe, last line of this list: at most 30 facts chosen by relevance plus the 10 most recent (`FACTS_TURN_RECENT`), the whole at most 4,000 characters (`FACTS_TURN_MAX_CHARS`), in `config.py`; slice 1 reports recall at 10, 20 and 30 and the values follow it. 4,000 is a sixth of today's block and twice Open WebUI's default.
- The query is the user's message and their previous one, so a short follow-up ("and for tomorrow?") keeps its subject.
- Words shorter than 3 letters are not scored; a fact's score from words is the sum of the rarity of the query words it contains.
- Words and meaning fused by rank (k = 60), as mem0's hybrid search does — superseded by the probe (last line of this list): meaning alone, words its fallback; no threshold on similarity, the bounds decide.
- The carried facts keep today's order (by creation) and format (`render_facts`), so the model sees the same lines, fewer.
- The distillation keeps seeing every active fact: it must find contradictions across all of them. Its own size is one roadmap line, not this Goal.
- No search tool for the model to fetch more facts (Letta's way): a second call a turn, added only if misses show in use — one roadmap line.
- The probe reads a database copy by path, read-only, reporting outside the repository owner-only, as `tools/probe_memory.py` does; its real cases never enter the repository, invented bilingual ones do.
- The embedding model enters the role only after slice 1 probes it (constitution 4): candidates `baai/bge-m3` and `intfloat/multilingual-e5-large` (0.01 USD per million tokens), `openai/text-embedding-3-small` (0.02), read from OpenRouter's live catalog on 2026-12-14.
- Slices 2, 3 and 4 are deployed together (the probe: words alone at 71%).
- Within 8,000 characters, the recent facts go first and meaning's fill in rank order; one that does not fit is passed over for the next.
- A retired fact's vector stays until the account is erased, as the fact does: no new real delete (constitution 8, 9); never read, the fact being inactive (AC11).
- The estimate counts the version's review and the slice of its corrections, left out of most estimates across the portfolio (count of 21 closed Goals, 2026-12-14).
- **After the probe (2026-12-14; copy of 2026-12-10, 55 facts, 12 cases the owner corrected):** words reach 71% of expected facts at 10, 81% at 30; `baai/bge-m3` 86% at 10, 100% at 30, query wait median 0.40 s; fused with words 76% at 10; `intfloat/multilingual-e5-large` 76% at 10, a query wait of 11.8 s; `openai/text-embedding-3-small` skipped, OpenRouter not refusing an impossible provider. Hence: the `embed` role is `baai/bge-m3`; the ranking is meaning alone, words only its fallback when the call fails (AC7) — fusion lost 10 points at 10; ten facts measure a median 4,611 characters, so the bounds become 10 by meaning plus the 5 most recent, at most 8,000 characters, a third of today's 26,822; slice 2 ships with slice 3, never alone, its words at 71% being worse than today's whole block. A small lot: AC8's journal line re-measures in service.

## Estimate

| Slices | Rounds expected | Money | Cap asked | Month to date | Clock time | Needed of the owner |
|---|---|---|---|---|---|---|
| 3 + review corrections | 4–6, plus 1 for the review's findings | 0.30–0.60 USD: rounds 0.15–0.45, the version's review ~0.10, its corrections ~0.03, the probe's embedding calls under 0.01 | 0.70 USD (owner, 2026-12-14) | 10.28 of 15 (2026-12-14) | 3–5 h | A copy of the production database on the workbench for the probe; the use after deploy |

Item 35g ran 9 slices against 4 estimated and 6 sessions against 2 (`docs/log.md`, 2026-12-13): this estimate assumes no new instruction to a model, which was 35g's cost.

## Slices

| # | Slice | Covers | Touches | Test command | Exercised in the app by | Done | Real lines |
|---|---|---|---|---|---|---|---|
| 1 | `fact-recall-rank` — `core/fact_select.py`: `words_ranking`, `meaning_ranking`, `fuse` (reciprocal rank fusion); `FACTS_FUSION_K`, `FACTS_WORD_MIN_CHARS` in `config.py`. ~40 code, 5 tests ~75 | AC2 (words score) | — | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_fact_select.py` | through 1b's probe | ✅ 2026-12-14 — second round taken; the first undone, two planted faults passing (min word length, count for rarity) | code 56, tests 103 |
| 1b | `fact-recall-probe` — `tools/probe_fact_recall.py` without calls: refusals, the cases file read from outside the repository, the read-only copy, recall at 10/20/30 and block size by words, the owner-only report; `report_path_error` and `write_owner_only` moved out of `probe_memory`; a section in `docs/operations.md`. ~120 code, 5 tests ~100 | AC2 (measured) | access | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_probe_fact_recall.py tests/test_probe_memory.py` | the owner running it on the copy | ✅ 2026-12-14 — taken in one round; its draft at 232 lines first split it from 1c | code ~120, tests 176 |
| 1c | `fact-recall-embed` — `--run`: a model receives real text only after its preference check passes (call with `OPENROUTER_PREFERENCES` answered well-formed, call asking an impossible provider refused); embedding calls through `core.deadline.post`; meaning and fused figures, waits, error kinds. ~120 code, 6 tests ~150 | AC1 (measured) | service | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_probe_fact_recall.py` | the owner running it on the copy, `--run` | ✅ 2026-12-14 — taken in one round, 0.0192 USD; one test corrected before it ("fused" found inside "refused") | code ~175 changed, tests ~215 |
| 2 | `fact-vectors` — `embed` role (`baai/bge-m3`, timeout 4 s) in `models.toml`; `_post`/`_vectors` moved from the probe into `core/embeddings.py`, the probe importing them; table `fact_vectors(fact_id, user_id, model, vector, created_at)` in `init_db`, erased in `delete_user_completely`, left out of `export_user`; a fact's vector written in the background after `apply_distillation`, missing ones in one batch call, at most 100 a turn. ~110 code, 9 tests × 15 + 20 moved = 155 | AC9, AC10, AC11 | access, data, service, undo | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_embeddings.py tests/test_db.py tests/test_db_accounts.py tests/test_account.py tests/test_probe_fact_recall.py tests/test_conversation.py tests/test_models_config.py` | a CLI turn that teaches a fact, then that user's vector rows counted | ✅ 2026-12-14 — taken in one round, 0.0277 USD; refused once, nothing paid, for test files not collecting on today's code; `config.py`'s protected-file finding read, its change the brief's | code ~150, tests ~200 |
| 3 | `facts-by-meaning` — `FACTS_TURN_MEANING` 10, `FACTS_TURN_RECENT` 5, `FACTS_TURN_MAX_CHARS` 8,000; `select_facts`: the message plus the previous one, ranked by cosine; `handle_turn` passes the selection to `build_system_prompt` and as `turn_facts`; AC8's journal line replaces MEM-5's 12,000 check; until slice 4 a failed call carries today's whole block. ~80 code, 9 tests × 15 + 30 rewritten = 165 | AC1, AC3–AC6, AC8, AC9, AC11 | access, data, service | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_fact_select.py tests/test_facts_block_size.py tests/test_conversation.py` | a CLI turn "¿qué cocino esta noche?" of a user past the bound carrying the vegetarian fact and writing AC8's line; then "what do you remember" lists every fact | ✅ 2026-12-14 — second round taken (0.0222 USD); the first undone (0.0191), the brief not saying a newest fact too long passes to the next newest | code ~80 |
| 4 | `facts-fallback-by-words` — when the meaning search refuses, stays silent or times out, words plus recency within the bounds, the journal naming the fallback's kind, never content; `fuse` and `FACTS_FUSION_K` moved into the probe, their only user. ~40 code, 4 tests × 15 + 15 moved = 75 | AC2, AC7 | service | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_fact_select.py tests/test_facts_block_size.py tests/test_probe_fact_recall.py` | the same CLI turn with the `embed` model broken; "Toby está enfermo" carries the Toby fact and the fallback line is written | ✅ 2026-12-14 — taken in one round, 0.0130 USD; the critic's tie in the words case fixed in the list before it | code ~40 |
| 5 | `review-fixes` — the review's (a)–(e): meaning ranks only when every active fact has a vector of the configured model and one length, else words with the kind `incomplete`, no call; `fill_missing_vectors` loops batches until none is missing, at most `EMBED_FILL_BATCHES` 10, stopping on a failure; `forget_fact` retires only an id carried this turn or on a line a placed list showed in the history, else today's "No active fact" result and a journal line; AC8's suffix names the whole block's size; `get_user_records`' docstring; the probe refuses a `--copy` inside the repository. (f) is the architect's. ~55 code, 2 tests × 15 + ~55 rewritten = 85 | AC2, AC6 (amended by (b)), AC7, AC8, AC10 | access, data, service | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_fact_select.py tests/test_facts_block_size.py tests/test_embeddings.py tests/test_probe_fact_recall.py tests/test_conversation.py tests/test_conversation_tools.py` | a CLI turn of a user past the bound with no vectors writing the `incomplete` warning and filling every vector in that turn's background; "forget that" for a fact not carried refused, then after "what do you remember" accepted | ✅ 2026-12-14 — taken in one round, 0.0182 USD; the critic's 800-line finding moved the rule into `core/fact_select.py`; the wrong-length vector left as it is (architect); exercised in the CLI, State | code ~60 |

### Notes

- Slices 2, 3 and 4 ship in one version, never apart.
- Existing tests slice 3 breaks (the search stands; tests 53 and 83 rewritten, 72 kept): `tests/test_facts_block_size.py` lines 58 and 87 — afterwards they assert the line names the carried block's size and the count carried of active. Searched: `grep -rn "FACTS_BLOCK_JOURNAL_CHARS\|facts block is\|What I know about the user" tests`. `tests/test_prompt.py` keeps passing: `build_system_prompt` still takes the facts it renders.
- Slice 3's list carries a case where cosine and a plain dot product order vectors differently (unnormalised lengths): slice 1's tests pass on a dot product, a break no test caught (2026-12-14).

## State

Questions 1–3 answered and the cap given (owner, 2026-12-14). Slice 1 cut in two by the critic's size finding, and 1b in two again by its draft's size (232 lines): slices 1, 1b and 1c taken. Spent 0.063 of 0.70 (four rounds, one undone). The probe ran on the owner's corrected cases (under 0.001 USD); its figures and what they decided are the last line of *Decided without the owner*. Slices re-cut as 2 `fact-vectors`, 3 `facts-by-meaning`, 4 `facts-by-words` fallback, shipped together; the ACs, the Service row and *Decided without the owner* updated to match. Slice 2 taken; spent 0.091 of 0.70 (0.063 before it, plus its 0.0277). Slices 3 and 4 taken; spent 0.145 of 0.70. Exercised in the CLI on a throwaway data folder (2026-12-14), an invented user of 40 distinct facts, the bound pinned at 3,000 so 40 pass it: "¿qué cocino esta noche?" carried 15 of 40, the vegetarian fact among them (meaning rank 3), and the reply used it; with the `embed` model broken (400), "Toby está enfermo" wrote the fallback warning, carried 15 of 40, the Toby fact first by words; "¿qué recuerdas de mí?" ran `list_facts` and listed all 40. Two findings, neither blocking: the first batch of 100 vectors timed out at 4 s on a cold call (the next ones took 1.3–1.8 s), the missing ones filled on a later turn as designed; and 200 facts made of 10 topics repeated crowded the vegetarian fact to rank 21, real facts not repeating that way (the probe on real ones: 86% at 10). Review run (owner's yes, 2026-12-14; 0.07 USD, two reviewers, `work/reviews/20261214-204013/`); Gitleaks clean on history, its six hits all in the ignored `.env`. Spent 0.215 of 0.70. Taken into slice 5, `review-fixes`: (a) meaning ranks only when every active fact has a vector of the configured model and its length, words otherwise with the kind `incomplete` — deploy day and a model switch included; the background fill runs batches until none is missing, at most 10 a turn (both reviewers); (b) `forget_fact` retires only an id this turn carried or `list_facts` showed (constitution 1; minimax 2); (c) AC8's suffix reads the whole block's size, so MEM-5's growth signal survives (minimax 4); (d) `get_user_records`' docstring names the vectors left out (minimax 5); (e) the probe refuses a `--copy` inside the repository (glm 4); (f) `no_embeddings`' dead branch removed (glm 7). To the roadmap: a batch failing on one fact's content stalls its window (glm 3). Dismissed: block sizes in English (`render_facts` uses the language only for the empty message; glm 5); the empty query's warning (the brief's decision; glm 6); a vector of a wrong length within one model (folded in (a), it counts as missing). Open, the owner's: OpenRouter documents `data_collection: "deny"` for embeddings only in its guide, its routing reference listing chat, responses and messages; slice 1c proved the `provider` object is read, not that this field is applied (minimax 3). Slice 5 taken (1,578 tests green); spent 0.233 of 0.70. The open question answered A (owner, 2026-12-14): OpenRouter's account privacy settings opt out of routing to providers that may train, paid and free — documented to cover all requests, embeddings not named; ZDR left off, it would narrow the chat roster. `baai/bge-m3` still answers under it (1,024 dimensions, checked 2026-12-14). Session closed at its context limit (2026-12-14). Slice 5 exercised in the CLI on a throwaway `TABRIS_DATA_DIR` (2026-12-14), an invented user of 40 short facts, the bound pinned at 800 (at 3,000 their 1,474-character block fit whole and all 40 were carried, AC4): with no vectors, "¿qué cocino esta noche?" wrote the `incomplete` warning, carried 6 of 40 by words and recency, and the turn's background wrote all 40 vectors; next session, by meaning, "olvida el hecho número 13" was refused with the journal line, "¿qué recuerdas de mí?" placed all 40, and the same request then retired fact 13 (`is_active = 0`). Seen, not blocking: on the refusal the model told the user fact 13 did not exist and offered the list — today's "No active fact" result, which AC6 keeps. Next: the deploy as `v0.2.10` (`docs/operations.md`, the owner answering `sudo`); then the Goal's close. The cases file and report stay in the owner's probe folder outside the repository.
