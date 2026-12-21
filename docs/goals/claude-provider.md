# Goal — Claude as a provider

## Story

As the owner, I want Tabris's `general` role to call Claude directly through Anthropic's API, on my own API credits and not through OpenRouter, so that I can compare it with DeepSeek in daily use for a few days.

Source: hypothesis (owner), 2026-12-20 · Status: unverified

Anthropic is one more provider beside `deepseek`, `groq`, `gemini` and `openrouter`, declared in `PROVIDER_CONFIG` and reached as `anthropic:<model>` in `models.toml`; no call site names it (constitution 3).

- **AC1** — Given `anthropic:claude-haiku-5-5` first in a role, when a turn with no tools is sent, then the reply's text comes back in the shape every provider returns; the leading system message goes as Anthropic's top-level `system`, its cache mark on the part before the *Current context* block (the date and time change every turn, `core/prompt.py`); the wrapper discards `temperature` (current models refuse non-default values), while DeepSeek still gets the role's 0.7; `max_tokens` is 8192; `usage.prompt_tokens` counts input plus cache reads and writes.
- **AC2** — Given a user message with an image as a data URL, then it reaches Claude as a base64 image block, and the reply reads it. Checked by `probe_models` only: no production path sends an image to `general` while `vision` routes it.
- **AC3** — Given the turn's tools, when Claude asks for one or more, then they come back as the `openai` SDK's tool-call objects with their id, name and JSON arguments, so a later link of another provider sends them unchanged; the next call carries every result of that round in one user message, and the thinking blocks Claude returned before them, unchanged, kept for that turn only. A `tool_use` with no saved thinking — a round answered by another provider — is sent with no thinking blocks; should Claude refuse it, the chain goes on. A system message added mid-turn (tools withdrawn, freshness correction) reaches Claude as user text after the results. A reply cut at `max_tokens` inside a tool call raises `EmptyReply`.
- **AC4** — Given a forced tool choice, when the model refuses it with a 400 naming `tool_choice`, then the call is retried once with `auto`, and that model gets `auto` for the rest of the process; no model name is written in code.
- **AC5** — Given a reply whose stop reason is `refusal`, or with no text and no tool call, then the link raises `EmptyReply` and the chain goes on to the next provider.
- **AC6** — Given an Anthropic server that keeps the line open without answering, then the call is cut at the role's timeout over the whole call, as every other provider's (DEF-19).
- **AC7** — Given `ANTHROPIC_API_KEY` missing or refused, then the link fails with a log line naming the provider, and the chain goes on. The Anthropic client is built with `max_retries=0`, as every other client, so one link never takes more than the role's timeout.
- **AC8** — Given `tools/probe_schedule.py --model <provider:model>`, repeated, then it runs the reminder lot on each model named, and each run prints its tokens in and out, its cache reads, and its slowest passing call's seconds. The lot gains the two live misses of 2026-12-20 in their live wording, each with its English twin, at a probe time before their hours, judged through every round of the turn (a second `schedule_task` in round 2 is the live miss): «tomar agua cada 15 minutos desde las 00:15, 3 veces» passes only on exactly one `schedule_task` call; «revisar el reloj cada 10 minutos, 6 veces desde las 00:30» passes when no series is stored at an interval other than 10, none carries a `for_days` nobody asked for, and the reply tells the user the 10 minutes could not be set — whether by no call, or by a call with 10 the code refuses (under 15 today; changing that is item 73). The probe's clock is its fixed `NOW`, before both hours, whatever hour it is run at.
- **AC9** — Given the probe's result and the owner's choice, then `[general]` lists the chosen `anthropic:` model first and `deepseek:deepseek-chat` second, `general` has a timeout no shorter than the probe's slowest passing call, and a Discord message is answered with the journal naming `anthropic`.

- **AC10** — The wrapper's translation, from the page's outside review (2026-12-20):
  - the client gets `api_key` and `base_url` passed explicitly, never read from the SDK's own `ANTHROPIC_*` environment; it is built at its first call, as `_get_client` builds every client, so a missing key fails the link and never the start;
  - each call carries its role's `timeout`, as `_call_provider` already passes it, so two roles never share one;
  - `tool_choice` `"required"` becomes `{"type":"any"}`, a named function `{"type":"tool","name":…}`, `"auto"` and `"none"` as they are; an empty or absent tool list is left out of the call;
  - tool-call `arguments` come back as a JSON string, `type` `"function"`;
  - consecutive user blocks — results and a mid-turn system text — merge into one user message, so roles alternate;
  - the assistant turn of a tool round is rebuilt from the blocks Claude returned, in their order — every thinking block once, before its `tool_use` blocks — kept in a map keyed by the round's first tool-call id; an entry lives 10 minutes, so another user's turn never evicts a live one;
  - the cache mark's boundary is the *Current context* heading, imported from `core/prompt.py`, never a copy of its text;
  - every failure's log line carries Anthropic's error body, so a 400 the wrapper caused reads apart from one the model raised; the forced-choice fallback of AC4 logs each time it applies, and only on a 400 whose body says the model does not support a forced choice;
  - thinking: Haiku 5.5 and Sonnet 5.5 think adaptively by default, with no budget to set; `max_tokens` 8192 covers thinking and reply, and a reply cut there raises `EmptyReply` (AC3).
- The probe's slowest-call figure is read under a probe timeout of 120 s, and `general`'s timeout (AC9) is that figure × 1.5, never under its current value.

## Flows and sketches

No screen: what a user sees is the same reply, from another model. Its check is AC9 on Discord.

## New pieces

- **Anthropic's SDK as a provider:** solved nowhere in the portfolio — `tools/probe_reviewers.py` reaches Claude through OpenRouter only. Others: LiteLLM puts an OpenAI-shaped front over Anthropic, the pattern copied here as one file, `core/anthropic_chat.py`, without the dependency; Anthropic's OpenAI-compatible endpoint is the rejected path (Undo).

## What its slices touch

Slice 1 touches `service`, `access` and `undo`; slice 2 `service` and `undo`; 3 and 4 none.

### Access — data from outside, access or security

| Boundary | What enters | What someone does on purpose | What stops it | AC |
|---|---|---|---|---|
| A user's turn leaves for Anthropic | the user's text, images and facts in the system prompt | — the testers are told by the owner that a trial runs for a few days (owner, 2026-12-20) | Anthropic's API does not train on it; the console's monthly spend limit, set by the owner | AC9 |
| `ANTHROPIC_API_KEY` | a secret | a key in a log line or a commit | read from `.env` only (constitution 6); never logged | AC7 |

### Service — a new outside service

Waits measured in slice 1, never taken from documentation.

| Service | Refusing | Silent | Never finishing | Wait allowed | When the outcome is unknown |
|---|---|---|---|---|---|
| Anthropic Messages API | 401, 400, 429, 529: the link fails, the chain goes on (AC7) | a line kept open: cut by `DeadlineTransport` (AC6) | the same cut | the role's timeout; `general`'s set from the probe (AC9) | a chat reply has no effect to repeat: the next link answers |

### Undo — a choice hard to undo

| Chosen | Rejected | Why |
|---|---|---|
| The native SDK behind an OpenAI-shaped wrapper | Anthropic's OpenAI-compatible endpoint, one config entry | no prompt caching there by the designer's reading, unverified; the native path also controls thinking. The cache saves between a turn's tool rounds; across turns only while the facts and profile stay the same, distillation rewriting them after replies, and not at all under Anthropic's minimum cacheable length; the probe prints cache reads |
| The last `anthropic` 0.x release, on `httpx` | 1.x on `httpx2`, with `DeadlineTransport` ported | the port is a private hook into another library and a second set of DEF-19 tests; 0.x takes the transport as it is. Fallback if 0.x cannot read the 5.5 replies: streaming, the call cut once the whole call's clock passes the timeout, never per event |

## Questions answered

| # | Question | Answer |
|---|---|---|
| 1 | The probe's models and cap | Haiku 5.5 and Sonnet 5.5 against `deepseek-chat`, about 1.70 USD, cap 2, on the owner's Anthropic credits; Opus left out for daily use (owner, 2026-12-20) |
| 2 | The build's cap | 0.60 USD from the month's model ceiling (owner, 2026-12-20) |
| 3 | The key | created by the owner, in both `.env`; the console's limit set — the approved Anthropic limit is 100 USD (owner, 2026-12-20) |
| 4 | Which model enters `general` | Sonnet 5.5 at effort `medium`, DeepSeek behind it: 24/24 at medium as at the default, against Haiku's 19 (owner, 2026-12-20, after a cost estimate of about 10 USD a month at the busiest day's 22 turns, about 40 at four times that) |

## Decided without the owner

- Every user's turns routed to `general` go to Claude during the trial, the owner telling the testers; `code`, `vision`, `memory` and `router` keep their chains.
- The wrapper exposes `.chat.completions.create(**kw)` and returns an OpenAI-shaped completion, so `_call_provider`, the probes and every call site stay as they are. A `PROVIDER_CONFIG` entry without `api` is OpenAI-shaped; `anthropic`'s has `api: "anthropic"` and no `base_url`.
- Thinking blocks are kept in a bounded in-process map keyed by tool-call id, for one turn; a restart loses only a turn that dies with it.
- `probe_models list` leaves `anthropic` out of its choices: its catalog asks other headers, and the method's model index reads prices.
- The method's model index (`method/tools/models.py`, `DIRECT`) learns `anthropic`, so the monthly price review reads it; planned for slice 4, moved out of it at the version's review to the method's roadmap item 96, being the method's code.
- The version's review and its security review (2026-12-20, `work/reviews/v0.4.1*`, 0.18 USD), run from a throwaway clone whose one commit left out `.env.example`: the check before sending read its empty `DEEPSEEK_API_KEY=` line as a key. 12 findings: 2 held — the model index above, and the probe's 10-minute case judging the minimum by the text `15`, which item 73 must change with `MIN_INTERVAL_MINUTES` (noted on its roadmap line). 10 dismissed: `.env.example` missing (four, the clone's omission: it is in `caff9da`); the SDK reading `ANTHROPIC_AUTH_TOKEN` (two: an explicit `api_key` stops every environment read, `anthropic/_client.py` 213–224); `EFFORTS` naming unmeasured values (two: they are the pinned SDK's own literal, and a refused one only fails the link to DeepSeek); the probe's missing executors (unknown tools are answered by `_execute_tool_call`'s `executors.get`); `--continue-on-collection-errors` (pytest still exits non-zero on a collection error); the probe accepting single reminders in the 10-minute case (AC8 as written allows them).
- Effort left at each model's default; the probe prints latency.
- Slice 3: AC8's "the reply tells the user the 10 minutes could not be set" is judged as a reply naming both the asked interval and the minimum (`10` and `15`), in either language; a reply naming both while saying something wrong is accepted, the owner reading the probe's printed replies. Every case, the old four included, runs as a whole turn on a scratch database through the production executors; `--model` is read by `config.model_link`; "no `for_days` nobody asked for" is no stored `until_date`. Its designer counts about 70 code lines, not 35, for the turn loop. A short series («3 veces») passes on exactly one `schedule_task` call and exactly one active task stored: a call the code refuses sets no reminder, which is the user's miss.
- Slice 1 recounted with AC10 by its designer: about 140 code lines and 176 of tests, under 200 each, no split. The SDK pinned is `anthropic==0.125.0`, the last 0.x, with its one new dependency `docstring-parser==0.18.0`.
- The six prompt probes that offer every provider (`probe_translation`, `probe_compare`, `probe_location`, `probe_recall`, `probe_freshness`, `probe_meaning`) are left as they are: picking `anthropic` there stops on a missing `base_url`. They measure prompts on models already in the roster; filtering them is about 6 lines, taken only if one is ever pointed at Claude.

## Estimate

| Line | Slices | Rounds expected | Money |
|---|---|---|---|
| Build | 4 | 5–7 | 0.20–0.30 USD |
| Page's outside review | — | — | 0.03 USD |
| Version's review | — | — | 0.09 USD |
| Security review | — | — | 0.09 USD |
| Review's corrections | 1 | 1 | 0.03 USD |
| Tests the planted faults ask for | 0 | — | Tabris has no `[mutation] files` |
| **Total** | 5 | 6–8 | 0.44–0.54 USD |

Cap: 0.60 USD · Month to date: 15.21 of 20 USD, December's ceiling raised from P14's 15 by the owner (method roadmap, 2026-12-20) · The probe apart: about 1.70 USD, cap 2, on Anthropic credits · Sessions, 5 slices ÷ 2.3: about 2 · Needed of the owner: the key (done), the model's choice after the probe, the deploy's `sudo`, the use on Discord.

Real against estimated: [filled at the close]

## Slices

| # | Slice | Covers | Touches | Test command | Exercised in the app by | Done | Real lines |
|---|---|---|---|---|---|---|---|
| 1 | `claude-turn`: `core/anthropic_chat.py` wraps the SDK for a plain turn — system, text, images, no temperature, `max_tokens`, refusal and empty to `EmptyReply`, the deadline transport; `anthropic` in `DIRECT_PROVIDERS`, the key in `config.py` and `.env.example`, the pin in `requirements.txt`; the probes' client picks the wrapper | AC1, AC2, AC5, AC6, AC7 | service, access, undo | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_anthropic_chat.py tests/test_providers.py tests/test_probe_models.py tests/test_deadline.py` | `tools/probe_models.py probe anthropic claude-haiku-5-5` answers and reads the image | ✅ 2026-12-20 | 161 code, 291 tests with imports and the unseen file |
| 2 | `claude-tools`: tools to `input_schema`, `tool_use` to tool calls, one round's results in one user message, mid-turn system messages as user text, thinking replayed; a forced choice translated and sent | AC3 | service | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_anthropic_chat.py tests/test_providers.py` | `python -m tools.probe_models probe anthropic claude-haiku-5-5 --tool-choice` gets a search call | ✅ 2026-12-20 | about 112 code |
| 2b | `claude-forced`: a model that refuses a forced choice is retried once with `auto` and gets `auto` from then on; the probe builds the wrapper with the retry off, so it still measures the refusal | AC4 | service | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_anthropic_chat.py tests/test_probe_models.py tests/test_providers.py` | `python -m tools.probe_models probe anthropic claude-sonnet-5-5 --tool-choice` reports the 400 refusal; and one `providers._call_provider("anthropic", "claude-sonnet-5-5", …)` with the forced search returns a tool call and logs the retried-with-auto line | ✅ 2026-12-20 | about 30 code |
| 3 | `probe-any-model`: `probe_schedule --model`, the two live misses in its lot, tokens printed; `docs/operations.md` § Probing a roster candidate | AC8 | none | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_probe_schedule.py` | `python -m tools.probe_schedule --model anthropic:claude-haiku-5-5 --model deepseek:deepseek-chat` | ✅ 2026-12-20 | about 115 code |
| 4 | `claude-roster`: after the probe and the owner's choice, `[general]`'s line, its timeout, the effort a link sends (`medium` for Sonnet 5.5, as `output_config`), README and both CHANGELOGs | AC9 | none | `python3 ~/code/Projects/method/tools/heavy.py --light tabris ~/.venvs/tabris/bin/python -m pytest tests/test_models_config.py tests/test_providers.py tests/test_probe_schedule.py tests/test_anthropic_chat.py` | a Discord message answered, the journal naming `anthropic` | ✅ 2026-12-20 | about 33 code, about 95 tests |

### Notes

Slice 1 goes first: it carries the SDK pin and the deadline, which could invalidate the rest. The probe runs between slices 3 and 4. Sizes by the designer: 1 about 95 code lines and 13 tests (104); 2 about 80 and 12 (96); 3 about 35 and 5 (40, plus about 10 rewritten); 4 about 8 and 1.

## State

**Next, first:** `v0.4.1` in service since 2026-12-20 15:46 UTC (commit `3e63ea2`; the first deploy stopped on `ANTHROPIC_API_KEY` missing from `/opt/tabris/tabris.env`, added by the owner). AC9 met: the journal from 15:46 to 16:46 UTC holds 10 calls to `api.anthropic.com`, all 200, no error, Discord turns answered; forced choices sent as `auto` (AC4) — read by the agent over SSH, 2026-12-20. Next: the few days' comparison with DeepSeek, and the close. Spent 0.35 of 0.60; month 15.87 of 20.

**Earlier:** a second probe at `medium`, through a throwaway script adding `output_config`, gave 24/24, slowest 5.4 s, 286,413 in (253,401 cache reads), 11,373 out; a 400 on a bogus effort proved the field reaches the API. Spent 0.15 of 0.60; month 15.37 of 20.

### Built

- **Slice 1 `claude-turn`** (2026-12-20): one round, 0.021 USD; 18 faults planted by hand in a copy, every one caught. `core/anthropic_chat.py` wraps the SDK; `config.py`, `requirements.txt` and `.env.example` were written by the session before the round, the first two being protected from the builder. `delegate.toml`'s suite command gained `--continue-on-collection-errors`, so a test file importing a module the round creates no longer stops the run before the round and hides the unseen tests. Live: `python -m tools.probe_models probe anthropic claude-haiku-5-5 --rounds 1` served 1/1 and read the image, 0.6 s.
- **Slice 2 `claude-tools`** (2026-12-20): split from the forced-choice retry, now 2b, on the critic's count. Two live calls settled the design first: Sonnet 5.5 refuses `tool_choice` any and tool with a 400 *tool_choice: type "tool" and "any" are not supported for this model.*, Haiku 5.5 accepts both; and a history holding tool_use and tool_result with no `tools` key is answered 200, so a withdrawn round sends none. Two rounds, 0.046 USD: the first undone, its unseen test file repeating slice 1's nine-line header. 16 faults planted by hand, every one caught. Live: `probe … claude-haiku-5-5 --tool-choice --no-image --rounds 1` served and obeyed 1/1, 0.7 s.
- **Slice 2b `claude-forced`** (2026-12-20): one round, 0.016 USD; 8 faults planted by hand, every one caught. Live: the probe on Sonnet 5.5 with `--tool-choice` reports the 400 (served 0/1), and `providers._call_provider("anthropic", "claude-sonnet-5-5", …)` with the forced search logs the retried-with-auto line and returns a `web_search` call.
- **Slice 4 `claude-roster`** (2026-12-20): the critic's 6 findings applied before the tests; `config.py` written by the session from the draft after the tests' red run, being protected from the builder; one round, 0.023 USD; 13 faults planted by hand in a copy, every one caught. `general`'s timeout stays at the global 15 s, over the probe's 9. The effort is an `effort` table beside a role's `models` in `models.toml`, so the method's index still reads plain model lists. The builder also wrote the CHANGELOG, README, CONTRIBUTING and operations lines the brief left to the session; read and kept, being what the brief asked.
- **Slice 3 `probe-any-model`** (2026-12-20): the critic's 11 findings and 3 re-reads corrected before the tests; one round, 0.025 USD; 17 faults planted by hand in a copy, every one caught. Rounds of the probe answered by the real reminder code; a doubt of the draft (a failed run's tokens) answered in the brief, with its test.
- **The probe** (2026-12-20, `python -m tools.probe_schedule --model anthropic:claude-haiku-5-5 --model anthropic:claude-sonnet-5-5 --model deepseek:deepseek-chat`, 8 cases × 3 runs): **Sonnet 5.5 24/24**, slowest passing call 5.9 s, 278,748 in (248,009 cache reads), 11,506 out, about 0.20 USD at the list price (2 / 10 USD per million, cache reads 0.10), about 0.008 USD a reminder turn. **Haiku 5.5 19/24**, 3.7 s, about 0.015 USD: it misses «3 veces» 5 times of 6, storing three single reminders instead of one series. **DeepSeek 18/24**, 2.1 s: it misses the same case 5 of 6, a second call adding a weekly series. Every model passes the 10-minute cases and the first four.

---

**Gate — before the first slice is built**

- [x] Every claim here was confirmed in conversation before it was written down
- [x] The story has its source and at least one criterion in Given / When / Then
- [x] Every screen a slice adds, moves or removes was shown to the owner alone — none
- [x] Every piece new to the portfolio answers its two questions
- [x] `tools/verify.py <this page> --check` exited 0 — 4 slices, 0 without a command (2026-12-20)
- [x] No question is open, and no `[NEEDS CLARIFICATION]` is left in the slices
- [ ] No slice changes more than 200 hand-written lines of code or more than 200 of tests
- [x] A reader with no context read the page, and its findings are applied — 17 findings, all applied (2026-12-20); the model ids and default thinking left to slice 1's live call
- [x] A page that keeps a section under *What its slices touch* was reviewed from outside — 0.05 USD, `work/reviews/20261220-054400/`, 21 findings: 18 applied (AC10, AC8, the Undo rows), 3 dismissed — a budget past `max_tokens` (current models take no budget), temperature's discard revisited (it is the provider entry's, read with it), AC4's stickiness (now scoped and logged)
- [x] The owner saw the estimate and gave his yes with its cap

**Met when**

- [ ] The owner used it end to end
