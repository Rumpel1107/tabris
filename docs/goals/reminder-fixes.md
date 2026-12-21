# Goal — reminders that end where they say, never repeat on a fault, and repeat every minute

## Story

As a daily Tabris user, I want my reminders to confirm the end they really have, never to repeat or stall on a fault, and to repeat every few minutes for a short run, so that "every 5 minutes, 6 times" works and nothing I set runs longer or louder than I asked.

Source: item 39's close and item 71's reviews (roadmap item 72); the owner's live use of `v0.4.0`, 2026-12-16 and 12-20 (roadmap item 73) · Status: observed

All names, places and times below are invented: a user in America/Lima, a second in Europe/Berlin; "now" is Sunday 2026-12-20 08:00 local unless a criterion says otherwise.

- **AC1** — Given "every Monday at 8, 5 times", stored and sent twice, when it is asked again, then the confirmation's last day is the 5th send's Monday, not two Mondays later; the same at the turn's recount. Rule on generated inputs: for any set of days, `times` and sends already made, the confirmed last day is the date of the last send the delivery would make — checked on `_last_for_times`, which takes and returns values.
- **AC2** — Given a reminder whose text cannot be built — `reminder_text` raises, on the command line or on Discord, where its call moves inside the send's `try` — then each failure counts as an attempt as TASK-8's refusals do, the claim is released, and after 10 counted attempts the task is done; each failure's journal line says "not shown", the task's id, its user, the count and the error's class, never the text, and the 10th says the task was dropped.
- **AC3** — Given a reminder sent whose record fails, then the process keeps it and retries only its record at the start of every delivery pass, every 30 s, until it succeeds, the journal saying "sent, not recorded" with the task's id at each failed retry; it is never sent again while kept. Given the database refusing every write for 20 minutes, the reminder is sent once.
- **AC4** — Given an interval series 09:00–19:30 every day, started Wednesday 16 until Tuesday 29, its next time stored as Sunday 20 09:00, when the same request is asked on Sunday 20 at 08:00, then the confirmation names what is left, «del domingo 20 al martes 29 de diciembre» / "from Sunday, December 20 to Tuesday, December 29", nothing new is stored and the count is unchanged. Today the duplicate path names the span from the call's own arguments, starting on Wednesday 16.
- **AC5** — Given a 45-minute series 09:00–19:30 whose stored next time is 09:00, Tabris down from 08:50 to 11:04, when it is asked again at 11:05 before the delivery pass has run, then the tool's result names 10:30 as sent now, late (TASK-7), and 11:15 as the time after it — never 09:00 — and the confirmation's span starts today.
- **AC6** — Given Europe/Berlin, every 15 minutes from 02:00 to 02:45 until 2027-03-28, then the confirmation's last day is 2027-03-27, the last day with a send: the 28th's window lies wholly in the spring-forward gap. For a `times` series whose count would reach the 28th, the gap's times are not counted (TASK-12), so the last day is the day of the last real send, 2027-03-29.
- **AC7** — Given, on Sunday, "recuérdame estirar cada 5 minutos, 6 veces, desde las 10:00" / "remind me to stretch every 5 minutes, 6 times, from 10:00", then one `schedule_task` call with `every_minutes=5`, `times=6`, `days=["sun"]` and no `window_end`; code sets the window 10:00–10:25 and the reply confirms «cada 5 minutos de 10:00 a 10:25» / "every 5 minutes from 10:00 to 10:25". One minute is accepted; zero, a negative or a non-whole number is refused with a reason; `times=1` is refused as a window too short, a single send being a plain reminder; a run that would pass 23:59 is refused. TASK-13's rule that `times` needs `days` stands.
- **AC8** — Given «tomar agua cada minuto de 9 a 20» / "drink water every minute from 9 to 20" — 661 sends a day — then nothing is stored and the model gets the reason: a series sends at most 60 times a day; «cada 5 minutos de 9 a 12» / "every 5 minutes from 9 to 12", 37 a day, is stored.
- **AC9** — Given a 1-minute series whose 10:00 send is claimed and sent, when its record lands at 10:01:20, after 10:01 came due — or its claim goes stale and is claimed again — then 10:00 is not sent again, nor counted twice, and the record moves the series only if no other record moved it since its claim; 10:01 goes on the next pass, without the late text, which is kept for a send more than 5 minutes past its time (TASK-7). Rule on generated inputs over the pure next-time computation (`next_occurrence`, `_catch_up`): intervals 1 to 15, delivery delays; the record conditioned on the due time is tested by examples, since it reaches the database.
- **AC10** — Given one minute, then the confirmation reads «cada minuto» / "every minute", as «cada hora» / "every hour" does.
- **AC11** — Given the probe, then the current wording's baseline is recorded, 3 runs on each of `general`'s first two models; the 10-minute cases expect a stored 10-minute series instead of a refusal, and the lot adds AC7's request, «cada minuto, 3 veces» / "every minute, 3 times", «cada 2 minutos, 3 veces» / "every 2 minutes, 3 times" and item 71's live miss «cada 15 minutos … 3 veces» / "every 15 minutes … 3 times", both languages (constitution 5). The candidate passes when every case passes all 3 runs on both models; if one model fails, the wording is revised once and probed again; if it still fails, the build stops for the owner.

## Flows and sketches

No screen. What a user sees is the confirmation's text, settled by the owner's answers: AC4's remaining span, AC10's «cada minuto» / "every minute", and AC7's existing interval confirmation. Its check is the use on Discord: a series asked twice, and «cada 2 minutos, 3 veces» / "every 2 minutes, 3 times".

## New pieces

- **A sent-but-unrecorded memory in the delivery process:** none in the portfolio. Others record the intent before the send (an outbox); here the database is what refuses, so the memory is the process's own, and one repeat after a restart mid-fault remains (TASK-8 amended).
- **A record conditioned on the claimed due time:** a compare-and-set, the pattern `claim_due_tasks` already uses on `claimed_at` (`core/db.py`).
- **`window_end` computed from `times`:** `for_days` already turns into until in code (item 71); the same here.
- Not reused unchanged, each as today → required: `_confirmation`'s plain path and the duplicate path in `schedule_reminder` ignore the sends made → subtract them; the duplicate path builds its span from the call's arguments → from the stored task after catch-up; `_last_for_until` checks only `window_start` → any grid time of an interval; `advance_task` and `finish_task` write unconditionally → only if `occurrences` is still the claimed count; `deliver_due` (`channels/cli.py`) and `_deliver` (`channels/discord_ch.py`) leave a text failure uncounted → count it through `count_refusal`; `_interval_text` reads "every 1 minutes" → "every minute"; `tools/probe_schedule.py` judges by `MIN_INTERVAL_MINUTES`'s text → by the stored series.

## What its slices touch

Slices 2, 3 and 4 touch `data`; slice 1 none.

### Data — a calculation of stored data

| What can fail | What the person sees | How the operator learns | Test |
|---|---|---|---|
| The confirmed last day differs from the last send | a wrong end date | nothing until a user says so | AC1, AC6: rules on generated inputs |
| A text that cannot be built | no reminder; after 10 attempts the task is done | journal: "not shown", the count, the error's class | AC2 |
| A record refused while the send succeeded | the reminder once, no repeat | journal: "sent, not recorded", the task's id, at each pass's failed retry, every 30 s | AC3 |
| A late record or a retried claim moving a series twice | a skipped or doubled send | journal: "no longer active, left as it was" | AC9: rule on generated inputs |
| A misread «cada minuto» | a refusal, then the model asks | journal: "refused, too_many_a_day" | AC8 |

No column is added; nothing is erased that TASK-15 and TASK-16 do not already erase.

## Questions answered

| # | Question | Answer |
|---|---|---|
| 1 | What replaces the 15-minute minimum | At most 60 sends a day per series; one minute allowed (owner, 2026-12-20) |
| 2 | A series asked again on a later day | The confirmation names what is left, as plain reminders do; no new column (owner, 2026-12-20) |
| 3 | One minute's wording | «cada minuto» / "every minute" (owner, 2026-12-20) |
| 4 | A reminder whose text always fails | Counted as TASK-8's refusals; done after 10 (owner, 2026-12-20) |
| 5 | The cap | 0.50 USD (owner, 2026-12-20), raised to 0.60 after the outside review, to cover the estimate's top (owner, 2026-12-20) |

## Decided without the owner

- Item 71's Goal keeps its own close; its live miss (a), «cada 15 minutos … 3 veces» with two confirmations, is diagnosed in slice 4 if it shares the cause of `times` without `window_end`, and otherwise stays with item 71.
- AC1's fix is `times` minus the sends made in both plain paths, as the interval path already does.
- AC5: the duplicate's next time is what catch-up would leave — the most recent missed time, sent late as TASK-7 says — then the next grid time after now; TASK-7 is kept, not amended.
- AC7: the model sends `days` for a one-day run, and the probe measures it; TASK-13's `times` needs `days` stands. `times=1` is refused as a window too short.
- The page's reader with no context (2026-12-20) found 14 points; all applied, none needing the owner.
- Rules carried from item 71 unchanged, named here because the page's outside review (2026-12-20) asked: `times` counts sends across all chosen days, not per day; a time passed while Tabris was down counts toward `times` (TASK-9), so a 6-time run caught up sends fewer and never past its window; `window_end` given beside `times` is kept, `times` ending the series; a repeated grid time at the autumn change is sent once (TASK-12), so the 60-a-day cap counts wall-clock grid times; a window ending before it starts is refused (`window_end_not_after_start`).
- AC3's kept send lives in the process that sent it. Another process could claim the task only once its claim is stale, after 5 minutes, and only if the database accepts writes again — by then the keeping process has recorded it on a pass, every 30 s.
- Every new text the user sees — AC4's remaining span, AC7's window, AC10's «cada minuto» — goes through `msg(key, language)` (`CONTRIBUTING.md`); the slice that adds it adds its keys in both languages.
- Item 71's live miss (a): if slice 4 finds it shares the cause of `times` without `window_end`, it gets its row in `docs/defects.md` at this Goal's close, so it outlives item 71's page.
- AC6: an interval's last day under `until` is the last chosen day on which any grid time exists.
- AC3 is fixed in the process, not the database, which is what refuses; one repeat after a restart mid-fault remains, written in TASK-8.
- AC9: the 5-minute stale claim stays, a record waiting on the user's lock while a model turn holds it past a minute; the separation is the record conditioned on the claimed due time. The 30-second delivery pass stays.
- `window_end` optional with `times`, so the model never computes an end (constitution 1); this needs slice 1's probe (constitution 5).
- The cap counts the window's grid times in a day, before anything is stored; `for_days`, `until` and `times` stay unbounded (item 71).
- The version's outside review (2026-12-20, `work/reviews/20261220-224604/`, 0.10 USD), 9 findings, two repeated. Fixed in one correction slice, `review-fixes`:
  - An older claim's record could still move a series behind a newer send already made (a 1-minute series, 10:00's record landing after the stale re-claim sent 10:05), so 10:01–10:05 went out again — against AC9. The record now moves a series only forward: it writes only while the row's `occurrences` is below the count it would write.
  - Discord's retry of a kept record waited on that user's turn lock inside the pass, stalling every user's reminders during one long turn; a kept retry now runs beside the pass, never in its way.
  - One minute read "every 1 minutes" / "every 1 min" in the tool's result and `list_tasks`, which the model echoes; both say "every minute".
  - The last day of an `until` series rebuilt the day's grid for every day walked, about 60 times the old cost for a far `until`; the grid is checked only on a day whose clock changes.
  - Left as is: a retried record saving the message twice needs `record_delivery` to fail after its database write, where only a list append and journal lines run; two command-line windows sharing one key while the database refuses writes may send a kept reminder twice — the command line is the developer's channel.
  - The version, which both reviewers read against an earlier `0.5.0` here: see the next bullet.
- Version `0.4.2`: this Goal fixes and completes the reminders already shipped, not a new capability (owner, 2026-12-20, overriding an earlier `0.5.0`).
- Tests estimated at 25 lines each, item 71's median.
- The journal's name for AC8's refusal, "too_many_a_day", is the designer's; slice 4's brief fixes it.
- Slice 3's design (designer and critic, 2026-12-20): the recurring path's `advance_task` and `finish_task` write only while `occurrences` still holds the claimed task's count, not its due time — a city change rewrites the due time between claim and record (`tests/test_schedule.py:623`), and a refused record would then be sent again once its claim went stale; a record that keeps failing for a reason other than the database stays kept until a restart, the journal warning every pass, written into TASK-8 as accepted; the process keeps an unrecorded send in `core/schedule.py` (`_unrecorded`), skipped by `claim_due` and retried by each channel before its claim; a text failure uses the refusal's wording ("refusal n of 10"), one shared `refusal_status()`; a refused conditioned write still saves the sent message to the conversation; its new tests go in `tests/test_schedule_interval.py`, `test_schedule.py` being at 756 lines.
- Slice 4's CHANGELOG lines also name slice 3's fixes, one "fixed" line each language — «Un recordatorio ya no se repite cuando falla guardarlo» / "A reminder is no longer sent twice when saving it fails" — since a user who saw a repeat noticed it (session, 2026-12-20).
- Slice 4's CHANGELOG, under a new `[Unreleased]` (session, 2026-12-20): two "added" lines — «Un recordatorio puede repetirse cada minuto, hasta 60 veces al día.» / "A reminder can repeat every minute, up to 60 times a day." and «Puedes pedir un recordatorio cada tantos minutos un número de veces, sin hora de fin.» / "You can ask for a reminder every so many minutes a number of times, with no end hour." —; and a "fixed" line for slice 2, as `CONTRIBUTING.md` asks of every change a user notices: «Al pedir de nuevo un recordatorio que se repite, la confirmación dice lo que queda y su último día correcto.» / "Asking for a repeating reminder again now confirms what is left and its right last day."
- Slice 4's design (designer, 2026-12-20): the model-facing refusals `run_past_midnight` and `window_too_short` (`times` 1 with no `window_end`; with one it is stored as today); a run ending at exactly 23:59 is stored; `JUDGE_STORED` removed and the probe's `by_arguments` key renamed `stored`; the probe runs again after the take on the production wording, `~/.venvs/tabris/bin/python -m tools.probe_schedule`. `docs/roadmap.md` and the other Goal pages naming the 15-minute minimum are the session's at close.
- A `times` run with no end hour whose window crosses the spring-forward gap (Berlin 2027-03-28, every 30 minutes, 4 times from 01:30) keeps its wall-clock window, sends fewer that day and carries the rest to the next chosen day, as AC6's `times` case does; pinned by a test, not refused — the refusal for a run past midnight reads the wall clock (critic and session, 2026-12-20).

## Estimate

| Line | Slices | Rounds expected | Money |
|---|---|---|---|
| Probe slice and up to three probe runs: baseline, candidate, one revision | 1 | 1–2 | 0.03–0.10 USD |
| Build | 3 | 3–5 | 0.05–0.25 USD |
| Page's outside review | — | — | 0.05 USD |
| Version's review | — | — | 0.09 USD |
| Security review | — | — | 0.09 USD |
| Review's corrections | 1 | 1 | 0.02 USD |
| Tests the planted faults ask for | 0 | — | Tabris has no `[mutation] files` |
| **Total** | 5 | 5–8 | 0.33–0.60 USD |

Cap: 0.60 USD, the owner's yes (2026-12-20; 0.50 first, raised to the estimate's top after the outside review) · Month to date: 15.87 of 20 USD (2026-12-20), December's ceiling raised from P14's 15 by the owner (method roadmap, 2026-12-20) · Sessions, 5 slices ÷ 2.3: 2.2, a third possible for the corrections · Needed of the owner: the cap's yes, the deploy's `sudo`, the use on Discord.

Real against estimated: [filled at the close]

## Slices

| # | Slice | Covers | Touches | Test command | Exercised in the app by | Done | Real lines |
|---|---|---|---|---|---|---|---|
| 1 | `minute-probe`: a candidate wording in `work/candidates/` (minimum one minute, `window_end` optional with `times`); the 10-minute cases, AC7's request, «cada minuto, 3 veces», «cada 2 minutos, 3 veces» and item 71's «cada 15 minutos … 3 veces» added, both languages; the judge stops reading `MIN_INTERVAL_MINUTES`'s text. Until slice 4 the code still refuses below 15 minutes and `times` without `window_end`, so the new cases are judged by the call's arguments, not by what is stored; the probe runs again after slice 4, judging what is stored | AC11 | none | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_probe_schedule.py` | `tools/probe_schedule.py --tool-file` on both models | ✅ 2026-12-20: round 0.021 USD, suite 2054 passed, one break planted and caught. Probe, judged by the call: baseline (production wording) DeepSeek 4 of 14 cases at 3/3, every new case missed — told the 15-minute minimum or calling once per time; Sonnet's baseline lines lost to a cut output, not re-run. Candidate (`work/probes/minute-candidate.txt`): Sonnet 5.5 42/42, slowest 3.8 s, 740,088 in (665,102 cache reads), 26,910 out, about 0.49 USD on Anthropic credits; DeepSeek 42/42, slowest 2.8 s | 41 code, about 176 tests |
| 2 | `reminder-ends`: the sends made subtracted in both plain paths; the duplicate's span from what is left and its next time after catch-up; the last day by any grid time existing; TASK-12 and TASK-18 amended for what they say of the last day | AC1, AC4, AC5, AC6 | data | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_schedule.py tests/test_schedule_interval.py tests/test_conversation_schedule.py` | a series asked twice on Discord | ✅ 2026-12-20: round 0.019 USD, suite 2072 passed, one break planted (the late text) and caught; AC4 and AC6's `times` case were already right, kept as guards | 55 code, about 130 tests |
| 3 | `reminder-delivery`: a text failure counted on both channels; a sent-but-unrecorded reminder kept by the process, its record retried at the start of every delivery pass; `advance_task` and `finish_task` conditioned on the claimed count (`occurrences`); TASK-6 and TASK-8 amended | AC2, AC3, AC9 | data | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_cli.py tests/test_discord_ch.py tests/test_discord_delivery.py tests/test_schedule.py tests/test_schedule_interval.py` | a reminder sent on Discord; the journal's lines | ✅ 2026-12-20: round 0.022 USD, suite 2090 passed; no mutation files, so seven hand breaks, each caught by its new test (claim skip, both retry loops, both conditioned writes, both text counts); guards 7 and 10 green; new file `tests/test_discord_delivery.py` | 89 code (draft), about 187 tests |
| 4 | `minute-reminders`: `MIN_INTERVAL_MINUTES` to 1, the 60-a-day cap, `times` without `window_end`, the probed wording into `SCHEDULE_TASK_TOOL`, «cada minuto», both CHANGELOGs, TASK-3, 13 and 18 amended for the minimum, `times` without `window_end` and the 60-a-day cap | AC7, AC8, AC10 | data | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_schedule.py tests/test_schedule_interval.py tests/test_conversation_schedule.py` | «cada 2 minutos, 3 veces» on Discord | ✅ 2026-12-20: round 0.043 USD, suite 2110 passed; four hand breaks, each caught (the one-minute wording, `run_end`'s midnight edge, `times` 1 with no end, the 60-a-day edge); the candidate file deleted | about 35 code (draft) plus docs, about 90 tests |

### Notes

Slice 1 goes first: if no wording passes, slice 4 changes. Slice 3 goes before 4: AC9 must hold before one minute is allowed. Sizes by the designer: 1 about 40 code lines and 3 tests plus 2 rewritten (100); 2 about 70 and 5 (125); 3 about 80 and 5 plus 2 rewritten (150); 4 about 70 and 5 plus 1 rewritten (150). Existing tests each breaks (search: `grep -rn "interval_too_short\|MIN_INTERVAL\|15 or more\|refused_minutes\|claim kept" tests/`): `tests/test_probe_schedule.py:25,110,263`, the 10-minute case becomes stored; `tests/test_schedule.py:141`, 10 accepted, 0 and "45" still refused, the reason without "15"; `tests/test_cli.py:165`, "not shown" with its count; `tests/test_discord_ch.py:556`, "sent, not recorded" and no second send. `tests/test_discord_ch.py:768` stands.

## Gate

Before the first slice is built:

- [ ] Every claim on the page was confirmed in conversation before it was written down — owner
- [x] The story has its source and at least one criterion in Given / When / Then — agent: the Story section
- [x] Every slice that adds, moves or removes something a user sees was shown to the owner as the screen he will see, alone, and he said yes to that screen — owner: no screen; the confirmation texts are his answers 2 and 3
- [ ] Every piece new to the portfolio answers its two questions — agent: the page's *New pieces*
- [x] `tools/verify.py <page> --check` read the page and exited 0 — tool: `tools/verify.py --check`, 2026-12-20, 4 slices, 0 without a command
- [ ] Every question the batch's design raised was asked and answered on the page; none is open — agent
- [ ] No slice changes more than 200 hand-written lines of code or more than 200 of tests — tool: `tools/delegate.py audit`
- [x] A reader with no context read the page, and its findings are applied — agent: *Decided without the owner*, 2026-12-20, 14 points applied
- [x] A page that keeps a section under *What its slices touch* was reviewed from outside, with the owner's yes — tool: `tools/review.py`, 2026-12-20, `work/reviews/20261220-181137/`, 0.05 USD; 14 findings, 13 applied in *Decided without the owner* and the slices, the cap's answered by the owner (0.60)
- [x] The estimate puts the Goal at two sessions or fewer — agent: the estimate's block, about 2
- [x] The owner saw the estimate's block and gave his yes with its cap — owner, 2026-12-20, 0.50 USD, raised to 0.60

It is met when:

- [ ] The owner used it end to end — owner

## State

**Next, first (2026-12-20):** `verify.py --check` passed and the reader with no context's 14 points are applied. The outside review ran (0.05 USD; spent 0.05 of the cap, month 16.19 of 20) and 13 of its 14 findings are applied. Cap raised to 0.60 by the owner. Slice 1's code taken: the candidate at `tools/candidates/schedule_task_minutes.json`, committed, since `work/` is ignored by git and its test would fail in CI; slice 4 deletes it with its test. Spent 0.09 of 0.60, plus the probe's Sonnet runs on Anthropic credits, about 0.85 USD (owner, 2026-12-20: option A, both models, the Sonnet part on those credits). Slices 1 and 2 done: the candidate passes 42/42 on both models, and slice 4 copies it into `SCHEDULE_TASK_TOOL` and probes once more judging what is stored. No question is open; the batch runs on. Slices 3 and 4 taken (rounds 0.022 and 0.043 USD): spent 0.15 of 0.60, plus the probe's DeepSeek calls, a few cents; month about 16.45 of 20. The probe ran again after slice 4 on the production wording, judging what is stored (`work/probes/minute-stored.txt`): Sonnet 5.5 42/42, slowest 2.1 s, 493,815 in (454,485 cache reads), 10,204 out, on Anthropic credits; DeepSeek 42/42, slowest 1.8 s. Every slice built. The version's review ran with the owner's yes (0.10 USD; spent 0.25 of 0.60, month 16.69 of 20); its findings and what is fixed are the first bullet of *Decided without the owner*. The correction slice `review-fixes` taken (2026-12-21): designed, read by the critic (six findings, all applied), tests and a draft blind to each other; its first round (0.024 USD) undone for an unseen test that cleared its own call list mid-test, corrected; the second (0.018 USD) passed on the draft and in full, 2118 tests; each of eight hand breaks — both forward-only writes, the retry awaited in the pass, the kept send never forgotten, a second retry, "every 1 minutes", the grid checked every day, the clock change never seen — failed at least one new test. Fix 4's premise was smaller than the review said (about 7 days walked, not a stall); kept, being cheap. Spent 0.29 of 0.60; month about 16.73 of 20. The security review of `v0.4.2` ran with the owner's yes (`work/reviews/v0.4.2-security/`, 0.09 USD; Gitleaks clean over 210 commits, its six working-tree hits all in the ignored `.env`): both reviewers found the same two, both confirmed — a kept send skipped only after its claim, so a retry committing mid-claim on Discord let a stale row send twice; and `times` never type-checked, a float or bool reaching arithmetic or the table. Fixed in the correction slice `security-fixes` (round 0.026 USD; 2134 tests; four hand breaks each caught): the kept ids are excluded inside the claim's query, and `times` is refused unless a whole number. Spent 0.41 of 0.60; month about 17.48 of 20. **No deploy until the routine failure, roadmap item 75, is solved (owner, 2026-12-21: a release is not new while what is in service fails)**; the changelogs stay under `[Unreleased]` and no tag is cut until then. **Next, in a new session (2026-12-21 close):** first, item 75 — the owner's own export is at `~/tabris-user1.json` on the workbench (mode 600, outside `~/code` so no backup holds it), read by the session and deleted once read; its fix joins this version; then `v0.4.2` cut, deployed, and the live checks of each slice and the close — with it `docs/roadmap.md`'s items 72 and 73, the other Goal pages naming the 15-minute minimum, and item 71's live miss as a row in `docs/defects.md`.
