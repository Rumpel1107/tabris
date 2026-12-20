# Goal — interval reminders

**Paused** 2026-12-20, for the Goal that lets `general` call Claude directly (owner's order). Left: the journal of the two misses in *State*'s last entry, their fix, then the close.

## Story

As a daily Tabris user, I want one reminder that repeats every N minutes inside a daily window, so that a request like "every 45 minutes from 9 to 20" is one task, one confirmation, and cancelled at once.

Source: live use of `v0.3.0` (owner, 2026-12-16) · Status: observed — "every 45 minutes from 9 to 20 on weekdays for 2 weeks" made 16 tasks, 16 confirmations, an hour nobody asked for (20:00) and an end date read as 1 January.

All names, places and times below are invented: a user in America/Lima, a second in Europe/Berlin; "now" is Wednesday 2026-12-16 08:00 local unless a criterion says otherwise.

- **AC1** — Given that user, when "recuérdame tomar agua cada 45 minutos de 9 a 20 de lunes a viernes durante 2 semanas" / "remind me to drink water every 45 minutes from 9 to 20 on weekdays for 2 weeks", then exactly one `schedule_task` call: `when="2026-12-16 09:00"`, `days` mon–fri, `every_minutes=45`, `window_end="20:00"`, `for_days=14`. One row is stored, `window_start` 09:00 taken from `when`, `window_end` stored as 19:30 — the last grid time, computed by code, so the confirmation, the list, the export and the duplicate check read one value — until 2026-12-29. The reply ends with «⏰ Te recordaré «Tomar agua» de lunes a viernes, cada 45 minutos de 09:00 a 19:30, del miércoles 16 al martes 29 de diciembre. Tienes 1 de 50 tareas activas.» / «⏰ I'll remind you of "drink water" Monday to Friday, every 45 minutes from 09:00 to 19:30, from Wednesday, December 16 to Tuesday, December 29. You have 1 of 50 active tasks.» The last time, 19:30, is computed by code.
- **AC2** — Then sends go out on each chosen day at the local times HH:MM = `window_start` + k·`every_minutes`, k ≥ 0, at or before `window_end` — 09:00, 09:45 … 19:30 — then at `window_start` on the next chosen day, never after until. The window's end is sent only when it falls on the grid: 9 to 21 every 60 sends at 21:00. Rule on generated inputs: every occurrence's local HH:MM is on the grid and within the window, on a chosen weekday, strictly increasing in UTC, and no local (date, HH:MM) appears twice, across Berlin's daylight-saving changes included (AC13).
- **AC3** — Given the same request at 10:40 the same day, then `when="2026-12-16 09:00"` is accepted although past: an interval task's `when` may be earlier than now on today's date, its HH:MM being the window's start. The first send is 11:15 today and the confirmation still says «del miércoles 16». Grid times before the task was stored are never sent, late or not, and never count toward `times`: `times=5` asked at 10:40 gives 5 sends from 11:15. If today's window is over, or today is not a chosen day, the first day is the next chosen day, and the confirmation names it. TASK-2 is amended to say so.
- **AC4** — Given an interval under 15 minutes; a `window_end` not after the start, or unreadable; fewer than 2 sends in the window; `every_minutes` without `window_end` or the reverse; `every_minutes` without `days`; an interval task's `when` on a date before today — then nothing is stored and the model gets a reason.
- **AC5** — Given `days` mon–tue, Monday 9–11 every 60 with `times=5`, then it sends Monday 9, 10, 11 and Tuesday 9, 10, and is done; the confirmation's last day is Tuesday. `times` counts sends.
- **AC6** — Given a 45-minute task 09:00–19:30 and Tabris down from 12:00 to 14:50, then on its return one late message, for 14:15; the missed sends count toward `times`, and 15:00 is sent on time. If the missed sends reach `times`, the late message is for the last occurrence within `times`, and the task is then done: with `times=3` and 09:00 sent before going down, 09:45 and 10:30 count, one late message for 10:30, and the task ends.
- **AC7** — Given the city changes from Lima to Berlin, then the next send keeps its local HH:MM on the grid, recomputed in the new zone; a grid time that does not exist that day goes to the next grid time that does within the window, else to `window_start` on the next chosen day (AC13), unlike TASK-19's one-gap-later.
- **AC8** — Given "¿qué tareas tengo?", then `list_tasks`'s line for the task reads `every 45 min 09:00–19:30 on mon–fri, until 2026-12-29`, beside the next time as today; one `cancel_task` ends the whole series.
- **AC9** — Given an active interval task, when the same request is asked again — at 08:00, or at 10:40 after sends went out — then nothing new is stored and the same confirmation is shown, the count unchanged. For an interval task the duplicate is matched on text, the set of `days`, `every_minutes`, `window_start` and the stored `window_end` — not on the end, which moves with the day of asking, nor on the next due time (TASK-18 amended). "de 9 a 20" and "de 9 a 19:30" every 45 are the same task.
- **AC10** — Given an export, then it carries the 3 new columns; erasing the account still erases the task.
- **AC11** — Given the probe, then the current wording's baseline is recorded on the real miss, 3 runs on each of `general`'s first two models; the candidate wording passes when, on every case of the lot and all 3 runs on both models, the model makes one `schedule_task` call whose arguments equal the case's expected ones — `when` with its HH:MM, `days`, `every_minutes`, `window_end`, `for_days`, and no `until`. The lot starts with the real miss, AC1's request, and "todos los días a las 8 durante 10 días" / "every day at 8 for 10 days", expected with all seven `days` and `for_days=10`. If only one model passes, the wording is revised once and probed again; if it still fails, the build stops for the owner.
- **AC12** — Given `for_days=N`, then until is the first send's date + N − 1, the first send being the first chosen day on or after `when`'s date with a grid time still ahead. `for_days` without `days`, with `until` or `times`, or below 1 is refused. "todos los días a las 8 durante 10 días" / "every day at 8 for 10 days" with `for_days=10` or `times=10` gives the same 10 days; TASK-10 and TASK-13 are amended.
- **AC13** — Given Europe/Berlin on 2027-03-28, then a grid time that does not exist (02:00–02:59) is skipped and does not count toward `times`; on 2026-10-25 a repeated HH:MM is sent once, at its first instant; its second instant is never an occurrence, so a first instant missed while down is caught up as TASK-7 says, never sent again an hour later. TASK-12 is amended for interval tasks.
- **AC14** — Given a run of 3 or more consecutive weekdays in Monday-to-Sunday order, then every recurring confirmation, item 39's included, names it as a range: «de lunes a viernes» / "Monday to Friday". A run never wraps past Sunday: sat, sun, mon reads «los lunes, sábados y domingos» / "on Mondays, Saturdays and Sundays". Whole hours read «cada hora» / "every hour", «cada 2 horas» / "every 2 hours"; other intervals in minutes. All seven days read «todos los días, cada 45 minutos de 09:00 a 19:30, desde el miércoles 16 de diciembre» / "every day, every 45 minutes from 09:00 to 19:30, starting Wednesday, December 16"; a first and last day equal, «el miércoles 16 de diciembre, cada 45 minutos de 09:00 a 19:30» / "on Wednesday, December 16, every 45 minutes from 09:00 to 19:30". TASK-10 and TASK-11 are amended.

## New pieces

- Three nullable columns on `scheduled_tasks`: `every_minutes`, `window_start`, `window_end` (HH:MM), each added in `init_db` only when `PRAGMA table_info` lacks it (constitution 7).
- `schedule_task` arguments `every_minutes`, `window_end`, `for_days`, in its definition at `core/schedule.py:20` and its dispatch at `core/conversation.py:648`. `window_start` is `when`'s HH:MM; `for_days` becomes until in code.
- `next_occurrence` and `_find_occurrence` take an optional window (every, start, end). Not reused unchanged: `get_active_tasks` and `claim_due_tasks` select named columns (`core/db.py:600`, `:621`) and gain the three; `_catch_up` and `record_delivery` pass the window to `next_occurrence` (`core/schedule.py:359`, `:395`); `reschedule_for_zone` (`:159`) takes the next existing grid time; the duplicate check (`core/db.py:574`) matches on the window; the export's column list (`core/db.py:545`) gains the three.
- A one-day interval is stored with `days` that weekday and until that date.
- `tools/probe_schedule.py`, adapted from `probe_recall.py`, and its section in `docs/operations.md`.

Outside solutions looked at: cron strings and RFC 5545 RRULE; cron already rejected in D28, RRULE's `BYHOUR`/`BYMINUTE` grid is the same idea as the window, kept as the model of the rule.

## What its slices touch

### Data — a calculation of stored data

Additive columns only; the occurrence grid is pure logic, tested by rule. Nothing is erased that is not already erased (TASK-15, TASK-16).

## Questions answered

| # | Question | Answer |
|---|---|---|
| 1 | The cap | 0.30 USD, every review as usual (owner, 2026-12-16) |
| 2 | The confirmation's variants | All four approved as AC14 writes them (owner, 2026-12-16) |
| 3 | The cap, at the reviews | Raised to 0.45 USD for both reviews and their corrections (owner, 2026-12-16) |
| 4 | Days holding a run of three plus another (mon, tue, wed, fri) | The list as today, «los lunes, martes, miércoles y viernes» (owner, 2026-12-16) |

## Decided without the owner

- Minimum interval 15 minutes; a window ends on the day it starts (crossing midnight refused) and fits at least 2 sends.
- A grid time that does not exist on the daylight-saving night is skipped and not counted: moved forward it would land on another send of the series (AC13).
- "During N days/weeks" is `for_days`, never an until-date written by the model: the live miss was the model computing it (constitution 1).
- No `window_start` argument: `when`'s HH:MM is the start, and an interval task's `when` may be past on today's date (AC3). One argument fewer for the model to get wrong.
- No code limit on several same-text calls in one turn: «a las 8, 14 y 20» is legitimate. The probe and the description carry the fix; a new miss becomes a probe case.
- A weekday run never wraps past Sunday (AC14).
- The probe takes a candidate wording from a file, so it is measured before the build round.
- Version `0.4.0`: repeating every N minutes is something new the user can do (`CONTRIBUTING.md`, Versioning).
- No upper bound on `for_days`, `times` or sends a day: TASK-3 refuses no horizon, the user asked for the series, and one `cancel_task` ends it.
- A model-written `until` on an interval task is accepted: a date the user names is legitimate. "durante N" reaching `until` is caught by the probe, whose expected calls carry no `until`.
- "Every day" is all seven `days`, as TASK-10 already has it; `days` is compared as a set.
- The page's outside review: 20 findings, 17 applied; dismissed: no code in a page review (the page is the change), no upper bounds (above), a model-written `until` refused (above) (agent, 2026-12-16).
- Tests estimated at 25 lines each, the median of item 39's slices.
- A no-context reader's 14 findings applied (agent, 2026-12-16).
- Slice 2's design (agent, 2026-12-16): `for_days` and its refusals move into slice 2, the probed tool offering it and AC1's confirmation needing its end; `times` with `every_minutes` is refused in slice 2 and slice 3 lifts that refusal for AC5; the stored `local_time` is the current occurrence's and moves with each send, `window_start` holding the start; an interval duplicate matches text, days, `every_minutes`, start and stored end, and a plain reminder's now also needs `every_minutes` empty; the weekday range uses singular names, «de lunes a viernes a las 08:00»; new tests in `tests/test_schedule_interval.py`, `tests/test_schedule.py` being near its length limit.
- Between slices 2 and 3, never deployed: `for_days` with `times` stores both, and `for_days` below 1 is refused as an until before the first send; slice 3's carried refusal rows settle both (third critic reading, agent, 2026-12-16).
- Slice 3's design (agent, 2026-12-16): the last day of a `times` series is computed exactly across daylight saving, by weeks where none falls, and a `times` reaching past 9999-12-31 is refused as `too_far`; a non-integer `for_days` is refused as `for_days_below_one`; a city change rewrites the stored local date and time, and an interval task pushed past its end is finished unsent; an interval duplicate ignores `times` as well as `until`; the model-facing list line counts in minutes; 90 minutes reads in minutes.
- A set of days holding a run of three plus other days (mon, tue, wed, fri) keeps the list as today, «los lunes, martes, miércoles y viernes»; the range is written only for a set that is one run. Built so, and asked of the owner at the stop, being a screen text (agent, 2026-12-16).

## Estimate

| Line | Slices | Rounds expected | Money |
|---|---|---|---|
| Probe slice and two probe runs | 1 | 1 | 0.032 USD |
| Build | 2 | 2–3 | 0.04–0.08 USD |
| Page's outside review | — | — | 0.033 USD |
| Version's review | — | — | 0.053 USD |
| Security review | — | — | 0.097 USD |
| Review's corrections | 1 | 1 | 0.015 USD |
| **Total** | 4 | 4–5 | 0.27–0.31 USD |

A third build round takes the top past the 0.30 cap: should the spend reach it, the batch stops for the owner. Planted faults: none, Tabris has no `[mutation] files`. Cap: 0.30 USD · Month to date: 13.44 of 15 USD · Sessions: about 2 · Needed of the owner: the deploy's `sudo` and the live use on Discord.

## Slices

| # | Slice | Covers | Touches | Size |
|---|---|---|---|---|
| 1 | `interval-probe`: `tools/probe_schedule.py` running the current against a candidate wording (`--tool-file`) on `general`'s first two models; the case lot starts with the real miss; its section in `docs/operations.md` | AC11 | — | code about 90, 4 tests about 100 |
| 2 | `interval-task`: the columns, the arguments and their checks but `for_days`'s refusals, `for_days` turned into until, the grid across daylight saving, claim and advance carrying the window, the interval confirmation in minutes, the weekday range, the description the probe chose. Cut on 2026-12-16: the draft came to about 235 lines; AC9, the hours wording, `for_days`'s refusals and the changelog moved to slice 3 | AC1–AC4, AC12's conversion, AC13's skip, AC14 but its hours wording | data | code about 180, tests about 148 written, plus the column test's rewrite |
| 3 | `interval-ends`: `times` counting sends (lifting slice 2's refusal of `times` with `every_minutes`), catch-up, zone change, the list line, the export; from slice 2: the duplicate on the window with its tool results read from the stored row, «cada hora» / «cada 2 horas», `for_days`'s three refusals. CHANGELOG, Added: EN "A reminder can repeat every so many minutes between two hours." / ES "Un recordatorio puede repetirse cada tantos minutos entre dos horas." Carried tests: `work/briefs/interval-ends.carried.md` | AC5–AC10, AC12's refusals, AC13's count, AC14's hours wording | data | code about 100, 6 tests about 150 plus the carried ones, about 30 |

Existing tests: no test asserts a five-weekday list, so AC14 rewrites none; `tests/test_schedule.py`'s test of an older database's columns gains the three new ones in slice 2; `tests/test_conversation_schedule.py:115`, which reads the tool's properties, is extended on purpose with the new ones in slices 2 and 3.

## State

**Now (2026-12-16):** questions answered, cap 0.30; a no-context reader's 14 findings applied; the page's outside review ran (0.05 USD, `work/reviews/20261216-144405/`), 17 of 20 findings applied. Spent 0.05 of 0.30; month 13.61 of 15.

**Slice 1 `interval-probe` taken (2026-12-16):** two rounds, 0.0104 (undone: the builder stopped before editing, `CONTRIBUTING.md` naming the host's `heavy.py` queue, absent in the box; the brief now says to run pytest directly there) and 0.0316; critic 10 findings, all applied; suite 1845/1845; code 155 lines. Probe live: the current wording 0/12 on both `deepseek-chat` and `hy4-flash` (hy4-flash made 15 calls a request, the real miss; deepseek wrote `until` or `times`); the candidate `work/candidates/schedule_task_interval.json` 12/12 on both. That file is slice 2's tool definition, copied as it stands into `SCHEDULE_TASK_TOOL`. Spent about 0.10 of 0.30. **Next:** slice 2 `interval-task`: a new `slice-designer` writes its brief and list from this page and the candidate file, its brief carrying the in-box test command; then critic, tests, draft and round.

**Slice 2 `interval-task` taken (2026-12-16):** cut from about 235 lines to 180 before its round (duplicate, hours wording, `for_days` refusals and changelog to slice 3; their tests in `work/briefs/interval-ends.carried.md`); critic three readings, 11 findings applied. Rounds: 0.061 (taken, 4 tests red: the builder did not copy the tool definition), 0.025 (undone: the correction brief named `work/candidates/`, which the box does not hold — a correction brief carries what it names inline), 0.0107 (taken). Code 173 lines; two breaks by hand, both caught. Spent about 0.20 of 0.30. **Next:** slice 3 `interval-ends`: a new `slice-designer` from this page and the carried file.

**Slice 3 `interval-ends` taken (2026-12-16):** critic three readings, 7 findings applied (one a crash: a duplicate whose row finished meanwhile); one round, 0.061; suite 1946/1946 in the round; two breaks by hand (hours wording, `for_days` with `times`), both caught. Every slice built. Spent about 0.26 of 0.30; month about 13.82 of 15. **Stopped for the owner:** the version's review (about 0.053) and the security review (about 0.097) plus their corrections (about 0.015) do not fit what is left of the cap. **Next, once he answers:** both reviews, then the deploy as `v0.4.0` and the live use on Discord.

**Reviews ran (2026-12-16), cap raised to 0.45 by the owner:** version 0.09 (`work/reviews/v0.4.0/`), security 0.09 (`work/reviews/v0.4.0-security/`), Gitleaks clean over history (the working tree flags only the ignored `.env`). Applied, documents only: TASK-2, 10, 11, 12, 13, 18 and 19 amended in `docs/behaviour.md`; DEF-30 for the live miss; roadmap row 71 brought current. Dismissed: a long `times` hangs the turn (measured: 3·10⁷ sends computes in 0.55 s, past that the calendar refuses it); a non-integer `times` (the dispatch refuses it before the tool); English-only examples in the tool's wording (the probe measured it, Spanish cases included; a change needs a new probe). Left to item 72: a duplicate asked on a later day confirms from that day, not the series' first; a duplicate asked while Tabris is down names a past next time; a window wholly inside the spring-forward gap on its last day names a last day with no send. No code round. Spent about 0.44 of 0.45; month 14.24 of 15. **Next:** the owner commits and tags `v0.4.0`, deploys with `deploy/remote.sh`, and uses it on Discord.

**`v0.4.0` in service (2026-12-16 20:41 UTC):** commit `1233017`, tag on origin; journal "starting Tabris v0.4.0 on discord", connected, no error. **Next:** the owner's live checks on Discord (AC1, AC9, AC8, AC2, AC4, AC5, AC14's hours), then the close: AC1–AC14 into `docs/behaviour.md`, the log entry, this page deleted.

**Live checks (2026-12-20), owner on Discord:** AC1, AC9, AC8, AC5 and the hours wording as expected. Two misses, not yet diagnosed from the journal: (a) a short series «cada 15 minutos … 3 veces» answered with two confirmations, one by `times`, one by window, the count 3 in both; (b) «cada 10 minutos de 9 a 12» was not refused back to the user: the model stored it every 15 without asking, offered six single reminders instead, and the stored series runs a week («del domingo 20 al domingo 27») nobody asked for. **Next:** the journal of both turns, then a fix — the owner first asked how to try Claude as `general`'s model.
