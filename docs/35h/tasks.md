# Tasks — 35h · Recite stored memory deterministically

## Slices

| # | Slice | Covers | Test command | Exercised in the app by | Dependencies: refusing / silent / wait | Done |
|---|---|---|---|---|---|---|
| 1 | The refactor, alone and first. `run_with_tools` returns a small result carrying the reply and the tool names the turn ran, instead of a bare string (plan D5); `handle_turn` reads the reply from it. No behaviour changes: every existing test asserts the same outcome through the new shape, and the ~30 call sites that read the return are updated with it. | — (enables AC5 and AC6) | `~/.venvs/tabris/bin/python -m pytest` | `~/.venvs/tabris/bin/python -m channels.cli` — hold a normal exchange, one that searches and one that does not; the replies are what they were before, which is the whole point of a refactor | none — no I/O is added or moved | ✅ |
| 2 | The capability. `core/prompt.py` gains the marker, the one pattern that recognizes it (tolerating case and inner spacing), the renderer extracted from `build_system_prompt` — every line-breaking character the standard library recognizes collapsed to a space, bracketed digits in content parenthesized, no active facts rendering as a new `core/strings.py` key in both languages — and the substitution, which removes any other marker-shaped token from the model's text before inserting the block in place of the first. `core/conversation.py` gains `LIST_FACTS_TOOL` (no arguments) and an executor returning the placement instruction and no fact content, registered in `handle_turn`'s tools and executors. `handle_turn` reads the facts again and substitutes as the last step of its reply cleanup, after the timestamp strip and the address filter, only when the result says the tool ran; it logs what happened — the tool ran, the marker was there or not, the block was inserted — so the slice ships with its own instrument. `prompts/persona.md` lines 19 and 33 and `CHANGELOG.md` in the same change. | AC1, AC2, AC3, AC4, AC5, AC7 | `~/.venvs/tabris/bin/python -m pytest tests/test_prompt.py tests/test_conversation.py tests/test_strings.py` | Two runs, because the default language is English and the one in use is Spanish. First, the CLI against a scratch `DATA_DIR` so the user is new: ask "what do you remember about me?" and read the no-facts line in English. Then Discord, in Spanish: "¿qué recuerdas de mí?" — every active fact as `- [id] content`, one per line, compared against the rows in the database; and "¿qué puedes hacer?" naming listing what it remembers | the database, one read at substitution. Refusing: an unreadable or missing path, the library raises — produced in a test by pointing the path at a directory. Silent: a lock held by the background distillation's write, which WAL lets a reader pass; if it ever did block, the bound is `DB_BUSY_TIMEOUT_MS = 5000`. Measured when built, 2026-09-28: 13 facts, 2.1 ms median, 3.9 ms worst of 20 reads. A read that refuses is answered in the user's own language where the list would have gone, not by losing the turn (review of 2026-09-28) | ✅ in service in `v0.2.0` |
| 3 | The net beneath it. In the branch that already holds the address and fresh-data cycles, a reply from a turn where `list_facts` ran and that carries no marker is asked for once more through the same `continue`, so the regenerated reply passes every check again; a reply that comes back without a marker a second time gets the block from the code, before its last paragraph (D25). A reply the code wrote gets neither. Each outcome keeps its journal line — `corrected`, `no marker, block placed by the code`, `reply written by the code, no list placed`. | AC6 | `~/.venvs/tabris/bin/python -m pytest tests/test_conversation_facts_net.py tests/test_prompt.py tests/test_conversation_tools.py` | Cannot be provoked on demand: the model either places the marker or it does not, and it cannot be made to fail deliberately in production. It stands on its tests and on the two correction cycles already in service (35i, 35j). Declared here rather than found out later | one more round on the model provider the turn already calls. Refusing: a provider error, covered by the ordered fallback. Silent: a hang, bounded by the 15 s `PROVIDER_TIMEOUT` the role already carries | ✅ built 2026-12-13 as slice `marker-net`, amended by D25: a second miss has the code place the block; tests in `tests/test_conversation_facts_net.py` |
| 4 | The fence beneath the call. In the same branch, a reply from a turn where `list_facts` did **not** run is compared against the user's own stored facts: copying three or more of them — or both, when only two are stored — sends it back once through the same `continue`, this time with `tool_choice` naming `list_facts`, so the regenerated reply passes every check again; a reply that copies them a second time is sent as the model wrote it. The comparison is the stored text, literally, on whitespace-and-case normalized text. `run_with_tools` receives the turn's facts the way it already receives `seen_urls`. Both outcomes keep their journal line. | AC8 | `~/.venvs/tabris/bin/python -m pytest tests/test_conversation.py` | The CLI against the development database, in Spanish: ask "¿qué recuerdas de mí?" plainly — the phrasing that recited without calling on 2026-09-25 — and read either `facts: recital without the call, corrected` followed by the block, or the same line twice with the model's own list. The turn must not be provoked by naming the tool | the model provider, one more round on the role the turn already calls. Refusing: a provider error, covered by the ordered fallback. Silent: a hang, bounded by the 15 s `PROVIDER_TIMEOUT`. The user's facts are already in hand from the turn, so no read is added | ❌ not built — item 35p. The counter it rests on shipped in `v0.2.0`; the fence waits for a month of journal saying how often the call is skipped |

## Notes

- Slice 1 is a refactor with no behaviour change and goes alone, because the method's size rule
  refuses a review that mixes a refactor with a new behaviour — and because the loud failure it buys
  (plan D5) is what slices 2 and 3 stand on.
- Slice 2 carries its own detection on purpose (the journal lines), not only the capability: without
  it, shipping the capability alone would teach nothing about whether the model places the marker in
  real use, which is the reason it precedes slice 3.
- Slice 2 is the tightest against the 200-line limit. If the renderer, the pattern and the tool
  together exceed it once written, the split is the renderer and the pattern first (no caller), then
  the tool and the wiring — decided here rather than during review.
- Slice 3 is what closes the silence of a marker-less turn; without it, such a turn behaves exactly as
  Tabris behaves today, which is no worse than before.
- Slice 4 was added on 2026-09-25, after slice 2 was built and exercised live: the model recited
  instead of calling the tool in two of three memory questions, which resolved the spec's open
  question 2 rather than leaving it to weeks of use. It goes last because it stands on slice 3's
  correction branch, and because what it measures — how often the call is skipped — is only
  observable once the capability is in service.
- Slice 3 must tell a model's reply from the code's own. When the freshness net withholds, the reply
  the turn returns was written by the code, while `tools_ran` still says `list_facts` ran — so a
  marker check that only asks "did the tool run and is the marker missing" would send a notice the
  model never wrote back to the model to be rewritten. Raised by the review of slice 1 on
  2026-09-25, before the branch exists. **Both reviewers raised it again against slice 2 on
  2026-09-28, one step further along:** the journal line is already wrong today — a withheld turn
  logs `facts: list_facts ran, no marker`, a miss the model did not commit, and the user loses the
  list they asked for. Slice 3 fixes the line as well as the branch; until it does, that count reads
  high.
- The third correction cycle this adds joins the unification item 35k already owns (D8 and D9 in
  `docs/35j/plan.md`): addresses, fresh data, and now the marker.
- Read against the other phase documents after the review of 2026-09-24: the spec's guarantee is the
  block, not the absence of a model paraphrase; the plan's D3, D4, D9 and D10 are what the slices
  implement in that order; and the system prompt's rendering changes on purpose (plan D6), which the
  spec now states rather than disclaims.

---

**Exit gate**

- [x] Slices in execution order
- [x] Each slice names its literal test command and how the real app exercises it
- [x] Each dependency has its refusing case, its silent case and its bounded wait as a number, or the slice says "none"
- [x] No slice changes more than 200 hand-written lines, tests included; one that would is split here, not in Review
- [x] No slice leaves code that nothing calls
- [x] The phase documents were read against each other; contradictions resolved or recorded
- [x] No `[NEEDS CLARIFICATION]` marker is left unresolved
- [x] Every claim here was confirmed in conversation before it was written down
- [x] `tools/review.py` ran on the phase documents with the spec as contract, before any code; every finding is resolved or recorded — run 2026-09-24, three reviewers, 16 distinct findings, all resolved in conversation and folded in above. **The documents changed on 2026-09-25** (AC8, the corrected failure row, open question 2 resolved, D13–D15, slice 4): that change is reviewed before slice 4 is built, not before slices 1–3, which this run already covered
