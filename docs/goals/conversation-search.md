# Goal — conversation-search

> Roadmap item **35f**. Anything not known goes in as `[NEEDS CLARIFICATION: the question]`, never as a plausible guess. Nothing is written here until it was confirmed in conversation. Evidence is cited by its mechanism — a count, a date, a screen — never by quoting data.

## Story

As a Tabris user, I want it to search our earlier conversations, by topic or by date, so that it can answer me about something we discussed even when it is no longer in its context.

Source: feedback (the owner's use, D18) · Status: unverified · Confirmed with the owner 2026-12-01; retention stays 30 days (owner, A).

- **AC1** — Given users A and B both have a stored message containing a word, when A's turn searches that word, then only A's messages come back.
- **AC2** — Given A has an undone message (`is_active = 0`) that matches, when A searches, then it is not returned.
- **AC3** — Given a stored message "La receta lleva 500 g de harina" / "The recipe takes 500 g of flour" (invented), when the search is "HARINA" / "flour", then it is found. The query is split into words on spaces and punctuation; case and accents are removed from both sides; a message matches when every word appears in it as a substring ("cafe" finds "café" and "cafetería"). A message with no text is never a match.
- **AC4** — Given the user's timezone is America/Lima (UTC−5, invented) and a message stored at 2026-12-02 03:00 UTC, when the search asks for 2026-12-01, then it is found, stamped with its local time in `stamp_time`'s format.
- **AC5** — Given messages across several days, when the search asks from 2026-11-24 to 2026-11-28, then only messages inside those local days come back, both ends included; a range whose start is after its end, or a date that does not parse as `YYYY-MM-DD` ("ayer", "12/01/2026"), is refused with a reason the model can read, and nothing is searched.
- **AC6a** — Given a search with neither words nor dates — a query that yields no word once split and stripped of accents ("¿?", "!!!") counting as no words — then it is refused with a reason the model can read.
- **AC6b** — Given words and dates in one search, then each narrows the other.
- **AC7** — Given a stored reply of Tabris of 15,000 characters, which the history window sends cut at `HISTORY_MESSAGE_MAX_CHARS`, and given it is the only match, when a search matches it, then its whole text comes back, the part the window cut included.
- **AC8** — Given nothing matches, then the tool answers a fixed "no stored message matches" line, and the model's reply says it found nothing rather than inventing (the tool's half by a test; the model's half read in the real app).
- **AC9** — Given more matches than fit, then at most `RECALL_MAX_RESULTS` (5) messages come back, newest first, and the whole result as the model receives it — headers, labels and notes included — is at most `RECALL_MAX_CHARS` (20,000): the newest are kept whole in order while they fit, the first that does not fit is cut to what is left and says so with its id, and the rest are left out. The newest match always appears: alone past the bound, it is cut to it, never dropped. The bound holds for any input, tested by rule over the pure function that fits the results, apart from the database read.
- **AC10** — Given an old message that holds pasted outside text with an order in it (invented), when it comes back, then it reaches the model inside `fence_tool_output`, as data: the tool is named in `UNTRUSTED_TOOLS`.
- **AC11** — Given the user's messages and Tabris's replies, then both are searchable, each result labelled with who said it (owner, A).
- **AC12** — Given a search runs, then the journal records that it ran and how many results it returned, never the query nor any content; a refusal's reason never repeats the arguments (owner, A).
- **AC13** — Given a message older than `MESSAGE_RETENTION_DAYS` that the daily purge has not yet erased, then the search does not return it: it filters on the retention window itself, with the cutoff `purge_old_messages` computes (UTC now minus `MESSAGE_RETENTION_DAYS`). No new copy of the conversation is stored anywhere (owner, A: no search index).

## What it protects, and its check

No screen changes: the user sees only Tabris's reply on Discord or the CLI. The check is a conversation in the real app, written in each slice's last column.

## New pieces

- **Conversation search tool** — not solved in another product here. Done as Letta's single tool (Apache-2.0, `conversation_search` from 0.16.8: optional words, optional start and end date, end date inclusive to end of day, each result with its time and who said it); the "untrusted data" notice from nanobot (MIT); matching as nanobot's, in Python with case and accents removed, instead of Hermes's FTS5 index, since 30 days of messages need no index and an index would be a second copy of the conversation under the constitution's deletions (principle 9). New in Tabris: every query scoped by user, which none of the three needed.

## What its slices touch

Slices 1 and 2 touch **access**: slice 1 the scoping and the fence, slice 2 the dates the model writes.

### Access — data from outside, access or security

| Boundary | What enters | What someone does on purpose | What stops it | AC |
|---|---|---|---|---|
| The tool's arguments, written by the model | Words and dates | A user asks Tabris to search another user's conversation | The user is taken from the turn's session, never from an argument; the tool has no user parameter | AC1 |
| The same arguments, malformed | A query with no words, a date in another shape | A search that matches everything, or a date silently dropped | Refused with a reason before any read | AC5, AC6a |
| A stored message coming back into a turn | Text the user once pasted from outside | An order hidden in a pasted page, replayed weeks later | The result is fenced as tool output, read as data | AC10 |
| The journal | A line per search | Reading what a user looked for from the server's journal | The line carries the count only | AC12 |
| The database | Rows past retention | Finding conversation the privacy deletion was meant to erase | No copy is made; the daily purge erases the only one | AC13 |

## Questions answered

| # | Question | Answer |
|---|---|---|
| 1 | Are Tabris's own replies searchable, or only the user's messages? | Both, labelled by who said it (owner, A) |
| 2 | What does the journal record of a search? | That it ran and how many results, never the query (owner, A) |
| 3 | How are words matched? | The user's active rows read in SQL, matched in Python without case or accents; no index (owner, A) |
| 4 | How much does a search return? | The 5 newest matches whole, 20,000 characters in all (owner, A) |
| 5 | How long is conversation kept? | 30 days, unchanged; no constitution change (owner, A) |

## Decided without the owner

- Messages already in the history window can match; the turn's own message cannot, as it is stored only after the reply.
- Undone messages are not returned; attachments are not searched, only the text.
- Dates are the user's local calendar days, both ends included, converted to UTC through `users.timezone`.
- Results come newest first, each with its id, local time and who said it.
- The texts the model reads — "no stored message matches", a refusal's reason — are not shown to the user and need no `msg()` key.
- `RECALL_MAX_RESULTS` and `RECALL_MAX_CHARS` live in `config.py`.
- The tool is `search_conversation(query, from_date, to_date)`, every argument optional, dates as local `YYYY-MM-DD`; its description, which is a model instruction, carries its examples in Spanish and in English. No persona line is added: the description alone tells the model when to search.
- The freshness classifier does not block: it forces `web_search` only on a turn's first round, and the new tool stays offered on the next. A wasted search on a "what did I say" turn is read in the CLI check, and taken up only if seen.
- Slice 1 adds the `CHANGELOG.md` line under `[Unreleased]`; the release is `0.3.0`, a new capability.
- No index on `(user_id, created_at)` until a search is measured slow; it would be additive.
- The tool's code goes in a new `core/recall.py` and its tests in a new `tests/test_recall.py`: `core/conversation.py` holds 755 lines.

## Estimate

| Slices | Rounds expected | Money | Cap asked | Month to date | Clock time | Needed of the owner |
|---|---|---|---|---|---|---|
| 2 | 2, plus 1 correction | 0.03–0.04 USD | 0.06 USD (yes, 2026-12-02) | 0.62 of 15 USD | one session | the outside review's and the tool probe's yes; the end-to-end use on Discord |

Real against estimated: [filled at the close]

## Slices

| # | Slice | Covers | Touches | Test command | Exercised in the app by | Done | Real lines |
|---|---|---|---|---|---|---|---|
| 1 | Find an earlier message by words | AC1, AC2, AC3, AC6a, AC7, AC8, AC9, AC10, AC11, AC12, AC13 | access | `~/.venvs/tabris/bin/python -m pytest tests/test_recall.py tests/test_conversation.py -q` | In the CLI: ask Tabris for a long, detailed recipe (invented) and note one quantity near its end, send 31 short messages (`MAX_HISTORY` + 1 exchanges, pushing it out of the window), ask for that quantity, and read in the journal that `search_conversation` ran — the reply gives it; ask about a word never said — the reply says nothing was found | ✅ | 73 code (new file) + 19 changed; 198 tests |
| 2 | Search by date or date range | AC4, AC5, AC6b | access | `~/.venvs/tabris/bin/python -m pytest tests/test_recall.py -q` | In the CLI: ask "¿de qué hablamos ayer?" — the reply cites yesterday's messages only | ⬜ | |

### Notes

- Slice 1 goes first: it carries the scoping and the fence every later search relies on. The two cannot merge: together their tests come to about 270 lines.
- For slice 1's designer: whether `tests/conftest.py` needs a neutral outcome for the tool, and `test_e2e_smoke.py`'s tool expectations.
- **The tool's description is a new model instruction (constitution principle 5):** before the release, a probe of invented turns in both languages, through `general`'s first model, counts how often the model calls the tool when it should and when it should not. It is a paid call of its own kind, asked of the owner with the outside review.
- **Outside review of the page** (`work/reviews/20261202-001815/`, 0.02 USD). Applied: a query with no words refused, a malformed date refused (slice 2 now touches access), the bound counted on what the model receives, the newest match never dropped, the retention cutoff the purge's, the CLI check reading the journal. **Rejected:** the result counted against the history window's budget (principle 12 bounds the history; a tool's output has its own bound, as `web_fetch`'s); the tool's fixed lines through `msg()` (they are for the model, which writes the reply in the user's language, as with every tool's output).
- **State at the session's close, 2026-12-02.** Slice 1 taken: one round, 0.0194 USD of the 0.06 cap (outside review 0.02 apart); suite 929 passed. Before it the round refused three times, nothing paid: module-level imports of the new code stopped collection, then a rule test generated empty entries no search can produce. Scoping broken on purpose: the two other-user rows failed. An older test (`test_db.py`, the only-writer scan) read the draft in `work/` and now skips it. **Next session, in order:** a new `slice-designer` for slice 2, `recall-dates` — tests in a new file, imported inside each test; a lone `from_date` to be decided and noted here; and slice 1's audit finding carried into it: the tool's description repeats `HISTORY_CUT_MARK`'s text instead of reusing it. Then the CLI check of both slices, seeding the window's 31 exchanges into a development user rather than typing them; then the description's probe (owner's yes, under 0.01 USD); then the build check, `/security-review` and release `0.3.0`.
- **Paused the same day for item 60** (owner, A; `docs/log.md`, 2026-12-02): built in the tree beside slice 1, uncommitted until the owner's commit; suite 978. Before slice 2, the next session runs item 60's Luna code trial and asks the owner the two questions that entry leaves open — `gpt-oss-120b` back in `code`, and whether the deploy before 2026-12-11 goes now or after slice 2 as `0.3.0`.
- Tabris has no `docs/behaviour.md` yet (`method/tools/layout.py`); the page was read against the constitution only.

---

**Gate — before the first slice is built**

- [ ] Every claim here was confirmed in conversation before it was written down
- [ ] The story has its source and at least one criterion in Given / When / Then
- [ ] Every screen a slice adds, moves or removes was shown to the owner alone, and he said yes to it
- [ ] Every piece new to the portfolio answers its two questions
- [ ] `tools/verify.py <this page> --check` read it and exited 0: every slice has its command, and every row a slice touches has its section
- [ ] No question is open, and no `[NEEDS CLARIFICATION]` is left in the slices
- [ ] No slice changes more than 200 hand-written lines of code or more than 200 of tests, and none leaves code that nothing calls
- [ ] A reader with no context read the page, and its findings are applied
- [ ] A page that keeps a section under *What its slices touch* was reviewed from outside
- [ ] The owner saw the estimate and gave his yes with its cap

**Met when**

- [ ] The owner used it end to end
