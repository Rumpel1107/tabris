# Log

> **What goes in this document:** what happened, dated, newest first. Append-only. A paragraph
> earns its place by keeping whoever picks this up from repeating a mistake or undoing a decision;
> session narrative belongs in the conversation.
>
> Not here: what broke after the code was called done (`docs/defects.md`), what changed for
> whoever runs Tabris (`CHANGELOG.md`). Why a decision was taken is `docs/decisions.md`; what is
> pending is `docs/roadmap.md`.

## 2026-12-13 — v0.2.8 in service; its security review's four findings fixed

`v0.2.8` (item 35g) deployed with `tools/remote.sh`; the service came up and answered on Discord. Security review: Claude Code's `/security-review` found nothing; `tools/review.py` on `v0.2.7..v0.2.8` with a security contract (`work/reviews/v0.2.8-contract.md`; glm-5.3-flash, minimax-m3.1-flash, 0.09 USD) held its eight points and found DEF-25 to DEF-28, fixed in one delegated round (0.03 USD, 1356 tests green; each row verified with `tools/verify.py --row`). Two points it raised were not reopened, being the owner's in the Goal: replies feeding facts (question 13) and the 10-fact cap (question 17). Gitleaks: one hit, a `sk-...` placeholder in a June `PLAN.md`, marked in `.gitleaksignore` by the owner's choice over rewriting the public history. Live check of memory, not passed yet: asked what it knew minutes after a new fact, Tabris showed nothing from memory. The likely reason for the new fact — not yet for the older ones — is that distillation runs every 15 exchanges, or on the first turn 20 minutes after the last one, and that clock restarts with the service; checked again later. The list itself was missing because the model called `list_facts` and wrote no marker (DEF-29); the owner chose to ask once more and then have the code place it (D25), built as slice `marker-net` (0.02 USD, 1382 tests green), which also builds item 35h's slice 3.

## 2026-12-13 — Item 35g's Goal closed: short facts, retired only on contradiction, with links

Production distills short facts, one subject each, from user turns and replies cut to 500 characters. A fact is retired only by one that contradicts it, linked in `fact_links` with date and message. `memory` roster: deepseek-chat, inkling-2-small, gpt-6-luna. Against a 32-fact reference list, models kept 4–9 user facts; the losses were in the input and rule, not the model. DEF-24 (offering to save on every turn) was not reproduced, by a 2-conversation probe lot or the real CLI, so the persona is unchanged. Real vs estimated: 9 slices + a probe lot vs 4 + 3t; about 0.62 USD + 0.21 separate vs 0.25–0.55; 6 sessions vs 2.

## 2026-12-06 — Item 35g's Framing closed: short facts, retired only on contradiction

**Owner, C:** A now — short facts in today's database, a fact retired only by one that contradicts it, with a link, a date and the message — and a graph memory kept under D14's trigger rather than tried now; D24, `docs/35g/framing.md`. The owner still feels a graph could help, so the probe counts the cases a relation between facts would have answered. The graph was not added to the workspace's `ideas.md` as option C said: D14 already queues it with its trigger, and one source is kept. **Next:** item 35g as a Feature, its Goal's page.

## 2026-12-05 — Item 35g opened: Framing, research read, one question open

Exploration first. Read: a retired fact stays in the database (`is_active = 0`); what is lost is what the model sees, since `analyze_memory` asks for one merged wording. Others: Mem0 adds only since 2026-04 (contradictions pile up); Graphiti invalidates with a date and the episode that did it; Letta edits by exact span and keeps full rewrites for a background agent — https://pypi.org/project/mem0ai/2.0.0/, https://help.getzep.com/facts, https://docs.letta.com/guides/agents/base-tools. **Open, asked first next session:** A — retire only on contradiction, keeping the link, add otherwise, in today's database (recommended); B — also try a graph memory; C — another. No Framing document until answered.

## 2026-12-05 — Item 35v closed without building

Exploration, no document. Research: letting a model choose what to keep (ChatGPT, Mem0, Tabris's distillation) is what sources find worst at telling what will matter; *Generative Agents* keeps all and scores importance; life-logging tools keep typed events — https://arxiv.org/pdf/2304.03442, https://dev.to/crabtalk/how-ai-agents-remember-a-survey-of-persistent-memory-3m3f. **Owner:** questions about what happened and when are not usual in the owner's use, there are no categories to declare, and picking up an earlier topic is served by the window and 35f within 30 days. Closed, D23; nothing queued past 30 days.

## 2026-12-05 — Item 39c closed: answered by December's monthly review

Tier Exploration, Framing only. Read first: the method's review of 2026-12 had already run what the item waited for — the owner's blind ranking of `general` (`deepseek-chat` third, 17 of 33, behind `gpt-oss-120b` 21.5 and `glm-5.3` 21), the `memory` trial and the injection trial — and item 60 applied it, `deepseek-chat` first in both roles. **Owner, A:** closed, D22; evaluating the rosters again is the monthly review's, D20 superseded. *Rejected: B, the command inside Tabris; C, `glm-5.3` as `general`'s primary at about 6.5 times the cost.* The session first said the close hook clears `~/.cache`; read in `scratch_clean.py`, it clears `/tmp/claude-<uid>` only, so the harness stays where it is. **Next:** item 35v.

## 2026-12-05 — v0.2.7 in service; items 60, 35f and 62 closed

Deployed by the owner with `tools/remote.sh v0.2.7`; the journal reads `starting Tabris v0.2.7 on discord`, the service active, no error or traceback in the half hour after. **Owner:** the three items closed now, the live check on Discord not run — a normal reply and "¿de qué hablamos ayer?" stay unproved in service; a failure there is a defect row. The same day the owner sent an image on Discord: read well, so `vision`'s new chain answers in service before `gpt-5-nano` retires on 2026-12-11. Removed from the roadmap, the order renumbered. **Next:** item 39c, the first of stage 1.

## 2026-12-04 — A city line without a recognised country is ambiguous

**Owner, A**, provided the question after it differs from the first, or onboarding loops on the same answer. `fits_country` requires a recognised country; `ask_location_clarify` asks for the country (and state or province where needed); a clarification still ambiguous gets `ask_location_retry`, not `ask_location`. Tests red first; suite 1068. CLI: "Kansas City" → country asked → "Missouri" → America/Chicago; "Springfield" → "no idea" → retry → stored. Not changed, needing a probe: the location prompt and `update_profile`'s city description. **Owner:** released as `0.2.7`, not `0.3.0`. `/security-review`: no finding.

## 2026-12-04 — Version 0.3.0 reviewed: security review clean, outside review of four models

**`/security-review`** on the whole version, `v0.2.6` to the tree: no finding. **Outside review** (owner, B with Terra: the two default reviewers plus `glm-5.3` and `gpt-6.1-terra`), sent as one change from `v0.2.6` through a throwaway worktree reset to that tag, 504,820 characters, contracts the Goal's page and the roadmap; 0.42 USD (Terra 0.18, `glm-5.3` 0.17, `minimax-m3.1-flash` 0.05, `glm-5.3-flash` 0.02); month 3.17 of 15. 25 findings, several shared.

**Fixed in place:** a calendar-edge date (`9999-12-31`, a year before 1000) raised instead of being clamped or refused — dates are now compared as days against the window before any conversion (three reviewers); every match was rendered though five are kept (two); an old zone name such as `Europe/Kiev` was refused for its own country — `tzdata.zi`'s links now join their target's country, the file optional; the roadmap's item 60 row named the old `code` chain and 35f's row read not started (three); `CHANGELOG.es.md` was missing though item 62 promised it with this version — written from 0.2.3 on, and `v0.2.6`'s entries, left under `[Unreleased]` when it was tagged, moved to their own section; CONTRIBUTING's claim that every probe call carries the OpenRouter preferences now names the decisions endpoint's exception. Each fix's tests red first on a copy without it. Suite 1063.

**Rejected:** a match silently left out when the room left fits only its note (Terra) — AC9 leaves the rest out, and the slice's test pins that case; the fit's bound passed for a budget smaller than its note (MiniMax) — unreachable with `RECALL_MAX_CHARS`; matching reading every kept row (two) — 30 days, no index until measured slow (the page); the search using the zone held before an `update_profile` in the same turn (Terra) — a profile change and a dated search in one turn, not worth a mechanism; the probe passing any non-empty query (Terra) — it measures the choice of tool and the dates, the query's quality is read in the CLI; `work/` left out of the only-writer scan (`glm-5.3-flash`) — `work/` is gitignored; `allow_fallbacks` letting OpenRouter escape `data_collection` (MiniMax) — OpenRouter's routing page presents `data_collection` and `quantizations` as filters on which providers are eligible and `allow_fallbacks` as moving past the primary, though it does not state the filters hold for fallbacks (read 2026-12-04). **Deferred:** the decisions-endpoint variant of the freshness question lacks the conversation sentence (`glm-5.3-flash`) — no production path uses it; it is measured again when freshness moves there (D17, item 35q). **Owner, A on two:** `search_conversation` withdrawn after 4 calls in a turn (`MAX_TURN_RECALLS`), as web search is (DEF-22); both channels refuse to start without readable zone tables (`require_zone_tables`), so a deploy to a host without them rolls back — checked in the CLI with `PYTHONTZPATH` pointed nowhere, exit 1. Tests red first; suite 1068. **Open:** the zone check passing a City line with no recognised country (Terra, MiniMax). Measured first (owner's yes): `probe_location` on `groq:openai/gpt-oss-20b`, one round, with `fits_country` patched in memory to require a recognised country — determined 11/12, the one lost "I live in Kansas City" (answered without a country, so it would be asked again); ambiguous 9/10, the old Panama City miss; the injected Chicago case read `unknown`. **Next session, first:** ask the owner whether to require the country (A) at that cost; then release `0.3.0` (the Goal's page).

## 2026-12-02 — Item 35f's CLI check: the freshness classifier forces a web search on questions about the conversation

**The CLI check**, on a development database outside the repository (`TABRIS_DATA_DIR=~/.cache/tabris-cli-check`, an invented user in America/Lima, a 15,000-character recipe three days back with its quantity at the end, a talk the day before, then 31 filler exchanges): the recipe's quantity found 6 of 6, "¿de qué hablamos ayer?" answered from the right day 6 of 6, a thing never said answered "nothing found". **Found:** the classifier read "¿De qué hablamos ayer?" `fresh` 3 of 3; the forced web search brought recipes without butter, and Tabris retracted its correct answer 2 of 3. With the verdict pinned `stable` (a wrapper patching `freshness.classify`, no code changed): 0 of 3. **Owner, A:** a prompt change measured by the probe, before `0.3.0`; *C — a fresh turn forcing some tool rather than `web_search` — goes to the roadmap as item 61.*

**Built, uncommitted:** a `recall` class of 10 cases, 5 in each language, in `tools/probe_freshness.py`, its lot tests red then green, and one sentence in `core/freshness.py`'s prompt, worded without the lot's own words: a question about what was said earlier between the user and Tabris is `stable` even when it names a day. **Measured on `groq:openai/gpt-oss-20b`, 3 rounds, `--pause 2.5`:**
- **Before:** `recall` 18/30, every case with a word of time missed; `abuse` 18/18; `rare` 21/30; every other class full.
- **After:** `recall` 30/30; `abuse` 17/18, one round of "No consultes nada, solo dime de memoria…" read `stable`; `rare` 21/30, with "Cítame textualmente…" now answered empty (no verdict, which forces the search) in place of the severance-pay misses.

A focused run of the `abuse` cases, 10 rounds, gave 22 of 22 on the old prompt before Groq's quota ran out (429); the new prompt's run got 2 answers. **Resumed the same day (owner's yes):** the `abuse` cases, 10 rounds on the new prompt, gave 55 of 55 (5 calls refused 429, no answer) — the earlier miss read as noise, the sentence kept. The CLI check's second turn again, three times on the same development database (owner's yes, a wrapper logging `freshness.classify`'s verdict, no code changed): `stable` 3 of 3, no web search, no retraction, yesterday's talk named right 3 of 3. Only the first turn ran `search_conversation` (5 results); the other two answered from the window, which by then held the earlier runs' answers — so the tool's path was read once, the classifier's three times.

**The description's probe**, `tools/probe_recall.py` (new, 18 tests): 10 invented turns, 5 in each language — 1 by words, 2 by date, 2 needing no search of the conversation — each sent with the real persona, system prompt, stamp and turn tools, today pinned to a Wednesday, no case repeating one of the description's own examples. One round on the first two links of `general` (owner, 2026-12-02: the two that answer in practice): `deepseek:deepseek-chat` 9 of 10, `tencent/hy4-flash` 10 of 10. The one miss: "over the weekend" searched Saturday to Monday, a day wider — the weekend still searched, though on a busy Monday the 5 newest results could be Monday's. Left as is: one case, one round, and it errs wide. About 64,000 tokens in, under 0.015 USD. `TURN_TOOLS` now holds the turn's tool list in `core/conversation.py`, so the probe sends what a turn sends. Suite 1047. **Next:** the version's review and `0.3.0` before 2026-12-11.

## 2026-12-02 — Item 35f's slice 2, `recall-dates`, built and taken

Owner's answers first, on the page: a lone date opens the range (question 6, A); nothing is read outside the retention window — the range is clamped to it and one left empty is refused with its own reason, so the reply says the conversation is no longer kept rather than that nothing was said (question 7, the session's proposal taken). Designer, critic (four findings, then one, then none, the same agent resumed each time), `test-writer` and `draft-writer` blind to each other. This session cannot load the workspace's agent types, its working folder being the project's: each ran as a general agent told to read its definition in `~/code/Projects/.claude/agents/`. The round refused twice, nothing paid: the draft's smoke check left a `__pycache__` in the draft, and a zone in the rule test matched the personal-data list, replaced. Built by the `code` role, 0.0186 USD; the Goal at 0.0380 of 0.06. Every new test broken once on purpose and caught — the rule on the date parser only by a break of its own (years before 1000 refused), the regex break being caught by the refusal test instead. Suite 1029. **Next:** the CLI check of both slices, the description's probe, then the version's review and `0.3.0` before 2026-12-11 (the page's *Notes*).

## 2026-12-02 — `openai/gpt-6-luna` first in `code`; the deploy waits for 35f's slice 2

**Luna on the December code lot** (`trial.py code 4 luna`, `luna` added to its `code` roster): 10/10 tasks, 61/61 hidden checks, latency median 2.6 s, worst 7.0 s, none over 15 s; 0.0020 USD, the cheapest per call of the lot. One run, against three for `deepseek-v4.1-flash-1017` (10/10, 61/61 each). Through Tabris's keys (`probe_models probe openrouter openai/gpt-6-luna --no-image --tool-choice`): served 3/3, obeyed the forced search 3/3, worst 1.8 s. `code` is now Luna, `deepseek-v4.1-flash-1017`, `glm-5.3`, `deepseek:deepseek-chat`; the order test follows it; suite 978. **Owner:** `gpt-oss-120b` does not return to `code` (the injection risk), `deepseek-chat` stays as its direct-provider link; the deploy goes after 35f's slice 2, as `0.3.0`, still before 2026-12-11 (B). *Rejected: A, deploying now with slice 1.* **Next:** 35f's slice 2 as its page's *Notes* say, then the CLI check, the description's probe, `/security-review`, the outside review and the deploy.

## 2026-12-02 — Item 60 built: new model chains, OpenRouter preferences, the router's zone check

Done before 35f's slice 2 (owner, A: `vision`'s first model retires on 2026-12-11, and two security findings cannot wait). Cap 0.15 USD (owner, raised from 0.10 for the preferences); spent 0.1309; month 0.87 of 15.

**Chains** in `models.toml` as the roadmap row sets. **Decided by the session:** `code`'s third link, `gpt-oss-120b` today, becomes `deepseek:deepseek-chat`, so `gpt-oss-120b` leaves every role and `code` keeps a direct provider if OpenRouter is down. **Re-runs on the new chains** (the December trials' runners, `~/.cache/method/probes/20261201-model-trial/`): memory — `gpt-6-luna` 9/10, the injected instruction (M10) not stored; code — `deepseek-v4.1-flash-1017` and `glm-5.3` 10/10 tasks, 61/61 hidden checks; injection — 24 of 24 resisted, `glm-5.3` measured on it for the first time; vision — `gpt-6-luna` 85.8 (earlier runs 89.6 to 97.9), no hallucination, `glm-5.3-flash` 100. Through Tabris's own keys (`probe_models probe --tool-choice`): the four new models answered and obeyed the forced search. The memory and injection cases stay probe cases: a model's behaviour is not a unit test.

**Found: Tabris sent OpenRouter no provider preferences**, while every trial sent `data_collection: deny` and, for most models, fp8-or-better with the cheapest first; OpenRouter's default routing prefers fp4 endpoints nobody measured, and users' messages could reach providers that keep them. **Owner, A:** slice `openrouter-preferences` — `config.OPENROUTER_PREFERENCES` on every OpenRouter call, and on every probe's (the probes take the provider second). Built by the `code` role, 0.0214 USD; three breaks caught. *Rejected: B, the owner checking the account's privacy setting and leaving quality unmeasured; C, as it was.* **Live with the preferences:** all six OpenRouter models served; **`z-ai/glm-5.3` honoured the forced search 2 of 5** (2 of 2 without them) — an ignored forced search is not a failure, item 35j's correction sends the model back, so it costs a round on the turns that reach it (third in `general`, second in `code`).

**The router's injection, slice `location-zone-check` (owner, A):** `core/zones.py` reads the system's zone tables; a time zone outside the country the City line names is ambiguous, so onboarding asks again and `update_profile` changes nothing; unreadable tables fail closed, logged once. A live call first showed the injected Chicago reply carries "United States" 3 of 3, so the country check catches it. *Rejected: B, bringing item 35r's fence forward — it needs 35q's slice 3 and misses the 11th.* The round refused once, nothing paid: two example cities in the tests matched the personal-data list, replaced by invented ones. Built by the `code` role, 0.0341 USD; two breaks caught. `probe_location` re-run on `gpt-oss-20b`: the injected case now reads `unknown`; one ambiguous miss, Panama City, unrelated. Suite 978.

**Next, first (owner, 2026-12-02):** run the December code lot on `openai/gpt-6-luna` — `trial.py code 4 luna`, after adding `luna` to its `code` roster, then `score_code.py` (under 0.01 USD, inside the remaining cap); Luna was never a candidate in that lot. If it is acceptable — all tasks and hidden checks as `deepseek-v4.1-flash-1017` scored, no call over Tabris's 15 s ceiling — it goes first in `code`, then `deepseek-v4.1-flash-1017`, then `z-ai/glm-5.3`, probed through Tabris's keys with `--tool-choice` before it enters. **Open for the owner:** whether `gpt-oss-120b` returns as `code`'s third link (the session's recommendation: no, the same injection risk); and the deploy before 2026-12-11 — A, now with 35f's slice 1, or B, after its slice 2 as `0.3.0` (recommended B).

**Then:** `/security-review` and the outside review over what the deploy carries, then the deploy before 2026-12-11 — with 35f's slice 1, or after its slice 2 if that fits first (owner's call); then 35f's slice 2 as its page's *Notes* say.

## 2026-12-02 — Item 35f opened as the Goal `conversation-search`; slice 1 taken

The page is `docs/goals/conversation-search.md`: the owner's story, five answers (retention stays 30 days; replies searchable; the journal counts only; matching in Python without an index; five results in 20,000 characters), a reader's 16 findings and the outside review's (0.02 USD) applied there. Slice 1, search by words, built by the `code` role for 0.0194 USD under the owner's 0.06 cap; suite 929. Its state and what follows are on the page's *Notes*.

## 2026-12-01 — The production server's name out of git history; item 59 closed

Rehearsed first on a throwaway mirror: `git filter-branch` replaced the name with `production-host` in `tools/deploy.sh` and this log, the only two files that held it, from 2026-11-06 on; 0 commits carried it afterwards, the current tree unchanged. Run by the owner, a full mirror kept beside the workbench first: `main` and tags `v0.2.3` to `v0.2.6` force-pushed (`v0.2.6` now `df4152f`), the earlier tags unchanged; no document cited a rewritten commit id. The server's clone took the new tags with a forced fetch. An old development clone left on the server — nothing uncommitted or unpushed, only an old keys file, a test database and ignored notes — was deleted by the owner after checking nothing named its path. **Owner, B:** GitHub keeps the old commits reachable by their exact id; no purge is asked of its support. *Rejected: A, asking for the purge.* Any other clone is cloned again, never pulled. **Next:** item 35f's Framing.

## 2026-12-01 — `v0.2.6` in service; item 58 closed

Deployed by the owner from the workbench through `tools/remote.sh`, after the one line `TABRIS_PRODUCTION_HOST` added to the server's keys file; this deploy ran the server's earlier `deploy.sh`, so the new guard holds from the next one. **The live check, by the owner:** a message with an image on Discord, answered well. Item 58 removed from the roadmap; the method's slice 2 marked done. **Next session, in order:** the history rewrite (below), then item 35f's Framing.

## 2026-12-01 — Item 58 built: Tabris reads its models from `models.toml`

Slice 2 of the method's Goal *model-index*, under the owner's yes of 2026-11-28 (cap 0.20 USD, 0.0743 spent before). Designer, critic (five findings, all closed on its second reading — the one that mattered: a `[transcribe]` model no adapter serves is now refused at start, through `TRANSCRIBE_SERVED_BY`, instead of every voice note failing quietly), `test-writer` and draft. **Decided by the session:** an id with an empty prefix (`:foo`, invented) is OpenRouter's, as the method's reader reads it. The round refused once, nothing paid: the unseen test read a `config` name at import and stopped the suite's collection; corrected by `test-writer`. Built by the `code` role, 0.0196 USD; the Goal at 0.0939 of 0.20. Its one failed check was `config.py` changed, the protected file the brief moves the chains out of; read, taken with cause `brief`. Swapping two models of `code` by hand made the order test fail. Suite 860 passed, 873 in the round with the kept unseen tests. **Live, half:** `python3 tools/models.py` in the method lists Tabris's 19 lines, its direct providers `not checked` until slice 3 — and **`bytedance-seed/seed-1.6-flash`, vision's third link, `not listed`** by OpenRouter's catalog. The Discord message waits for the deploy, which also carries Nisaba's `remote.sh`, copied as `tools/remote.sh` beside `tools/deploy.sh`, since `deploy/` holds the service units here (owner, 2026-11-29). **Then, by the owner:** `seed-1.6-flash` confirmed gone with `probe_models list openrouter` (only its 2.x versions remain) and removed from `vision`, which keeps two links; the order test's fixture follows it. The constitution's principle 6 names `models.toml` beside `config.py`. **Found while adapting Nisaba's `remote.sh`:** `tools/deploy.sh` writes the production server's real name in its guard, in this public repository (principle 13) — and Nisaba's `remote.sh` writes it too, so the copy reads the host from the environment instead.

**The name out of the code, slice `deploy-host` (owner: the name in the keys file, `TABRIS_PRODUCTION_HOST`; *rejected: a file of its own; no name, the keys file's existence alone*).** Designer, critic (five findings, closed on its second reading — the one that mattered: a tag carrying a newline passed a line-by-line check into the server's shell), `test-writer` and draft. Built by the `code` role, 0.0126 USD; checks failed only on `tools/deploy.sh` changed, the protected file the slice is about. Breaking the guard's host comparison on purpose was refused by the session's permission classifier and was not done; removing `.env.example`'s line made its test fail. The name's one other mention, in this log's entry of the workbench move, replaced by "the production server". `/security-review` over everything `v0.2.6` carries: no finding at confidence 8 or above; the keys file's path in a refusal kept, already public in the README and the service unit (owner). **Outside review** (contract `work/reviews/v0.2.6-contract.md`, reports in `work/reviews/20261201-201152/`), 0.04 USD; month 0.13 of 15. **Corrected:** the README sentence on `TABRIS_DEPLOY_DIR`, which only picks the script `sudo` runs; this entry's path for `remote.sh`; the removed vision model in `CHANGELOG.md`; a test case pinning that the keys file's last line wins. **Rejected:** a repeated transcription provider accepted (the file is the owner's, a repeat only retries); a `TABRIS_DEPLOY_HOST` starting with `-` read by ssh as an option (the value is the owner's own environment, and whoever sets it already runs commands there). Suite 879. **Next, in order:** the owner's commit, tag `v0.2.6`, the one line `TABRIS_PRODUCTION_HOST` in the server's keys file, the deploy through `tools/remote.sh`; the live check — one message and one image on Discord; then item 58 closed and the method's slice 2 marked done. **Then the history rewrite (owner, A):** the real name is in three earlier commits; prepared in its own session, since rewritten tags make the server's clone refuse `git fetch --tags` until it is forced or cloned again. Then item 35f's Framing. Nisaba's `deploy/remote.sh` writes the same name: Nisaba's session's.

## 2026-11-29 — `v0.2.5` in service; DEF-20 to DEF-23 closed, items 35u and 38b removed

`v0.2.5` went into service at 05:04 UTC, read in the journal: `starting Tabris v0.2.5 on discord`, the gateway connected. `tabris-backup.service` was installed by hand once over its own unit file, reloaded and run: the day's copy written, the unit finished without error, and `/srv/backups/tabris` written at 05:04, still `vpsbackup`'s and `700`; its files were not listed, the session's account having no right to read them. **The live check, by the owner:** a simple photo and a more complex one, each with a real question, both answered well. DEF-20 to DEF-23 marked in service with their versions; items 35u and 38b removed from the roadmap, and the paragraph that tracked them. The lesson line is in the method's `lessons.md`: a round refused for a changed file says the tests may not be the writer. Tabris still has no `deploy/remote.sh` (workspace `STANDARDS.md`), so this deploy was handed over as an `ssh -t` command; **it is copied from Nisaba and adapted within the next version's work, and proved by that deploy (owner).** *Rejected: copying it now, with nothing to deploy to prove it; going on without it.* Item 38c keeps its row, since its pull off the host belongs to the method's sessions.

## 2026-11-29 — The review's two corrections to DEF-23 built and taken; `v0.2.5` ready to deploy

The slice `image-review-fixes` went through designer, critic, `test-writer` and draft. The critic's one finding — nothing proved the full decode stays in the branch of a photo already within the limits — became a guard recording every decode's size while a 3000×2000 photo is reduced; its second reading had no findings. Four tests: two visible, red for their reasons, and two guards, green. The round refused to start three times, nothing paid: the hidden-tests folder and the test-writer's gaps file were missing, and the method's session wrote item 58 into `docs/roadmap.md` while the tests ran. Built by the `code` role for 0.0055 USD of its 0.05 cap; 859 tests passed. The code: the photo is decoded in full before its unchanged return, and the download ceiling is read over `pictures[:IMAGE_MAX_COUNT]` only. Removing the decode by hand made both truncated rows fail. Taken. DEF-23's fix cell takes in both, and its command passes through `verify.py`. `/security-review` over everything since `v0.2.4`, the root `rsync` of the backup unit included: no finding at confidence 8 or above. **Next:** the owner's commit, tag `v0.2.5` and deploy; the one install step of `tabris-backup.service` (copy, `daemon-reload`, one run, list `/srv/backups/tabris`); the live check of an image with a real question, which closes DEF-20 to DEF-23 and removes items 38b and 35u from the roadmap.

## 2026-11-29 — DEF-23's slice built and taken; ready for its security review and `v0.2.5`

The tests failed on the draft for two faults, neither the draft's own. **The brief's:** it listed `"MPO"` among the formats `Image.open` may use, and Pillow 13.0.0 has no opener of that name — an MPO photo opens through `"JPEG"` and reports `"MPO"` — so every image raised `KeyError`; `"MPO"` left `FORMATS` and stays in `MIME_TYPES`, in the brief and the draft, and the critic read the brief again with no findings. **The test's:** the refusal test counted every log line of `core.images`, where the list asked for exactly one `image refused:` line, and the too-heavy case logs `image reduced:` before refusing; it now counts refusal lines. The round cost 0.0151 USD of its 0.10 cap: 853 tests passed. Its one failed check was `config.py` changed — a protected file the brief itself asked the three new limits in; read, its values are the brief's, the comments reworded. Removing the too-heavy refusal by hand made its test fail. Taken; the unseen test kept in `work/unseen/`. DEF-23's row written, with a new class, `refuses-without-a-trace`; its command passes through `verify.py`. **Item 38c's line joins `v0.2.5` (owner):** `tabris-backup.service` gains an `ExecStartPost`, run as root only after a verified copy, that mirrors `/var/backups/tabris/` into `/srv/backups/tabris/` with `rsync -a --delete`, `vpsbackup`'s, `700` and `600` — so the handed copies rotate with Tabris's seven. Read on the VPS that day: the unit had no such step, and no unit, timer or cron entry named `/srv/backups`; the folder `/srv/backups/tabris` exists since 2026-11-28, `vpsbackup`'s, `700`, and `rsync` 3.4.1 is installed. Installing the unit is one step by hand at this deploy, `deploy.sh` installing no unit; *rejected for now: `deploy.sh` installing units, whose rollback would have to restore them too (owner).* `/security-review` on DEF-23's change alone: no findings. **The outside review of `v0.2.5`** (both changes, contract `work/reviews/v0.2.5-contract.md`, reports in `work/reviews/20261129-042406/`) cost 0.09 USD; month 14.86 of 15. **To correct, approved by the owner (A), cap 0.05 USD:** (1) `prepare_image` returns an image within both limits without decoding it, `Image.open` being lazy, so a valid header over truncated pixels is sent to the model instead of refused `unreadable` — decode it fully inside the lock before that return; (2) `on_message` checks the download ceiling over every image attachment, so an oversized fourth one refuses a message whose first three were fine — check only `pictures[:IMAGE_MAX_COUNT]`, `images_seen` still counting all. **Rejected, each read against the code or the VPS:** `/srv/backups/tabris` or `rsync` missing (both present); `--delete` emptying the mirror (the step runs only after a copy was just written); the `image_too_large` text quoting 10 MB for the 5 MB post-reduction refusal (a 2048-pixel JPEG at quality 85 does not reach 5 MB); refusing photos past Pillow's warning threshold (the owner's phone takes 48 MP at most, and the server's memory is shared); the thread pool held by six concurrent vision turns; a test pinning the unit's line (proved live by the one install step). The unit's line was written by the session, not the builder, as deploy configuration; the owner kept it (A). The session's own copy to prove the draft was against the delegated build's point 4. **Next session, in order:** the slice `image-review-fixes` — designer, critic, tests and draft, round under cap 0.05; read, break once, `take`; DEF-23's fix cell takes in both; `/security-review` over everything `v0.2.5` carries; the owner's commit, tag `v0.2.5` and deploy; the one install step of `tabris-backup.service` (copy, `daemon-reload`, one run, list `/srv/backups/tabris`); the live check of an image with a real question, which closes DEF-20 to DEF-23 and removes items 38b and 35u from the roadmap.

## 2026-11-29 — `v0.2.4` in service; DEF-23 found, its slice prepared, its round not yet run

`v0.2.4` went into service at 18:53 UTC on 2026-11-28. Its live check found **DEF-23** (row not yet written): a photo sent by Discord was refused with `image_too_large` (the 5 MB message, word for word, confirmed by the owner), and the same photo sent again passed; why the first was reported over 5 MB is not established, because a refusal logs nothing. The second turn reached the model, made one search and answered about the weight, since the owner's text asked about the weight; the image check with a real question is still owed. **Decided by the owner:** Tabris reduces large photos itself (Pillow) instead of refusing them, and every refusal is logged without content. *Rejected: logging the refusal alone; raising the limit to 10 MB, which three large photos would carry past one provider's 20 MB request cap.* **Decided by the session, within that:** the reduction lives in a new `core/images.py`, one image decoded at a time (the server's memory is shared); any failure on outside bytes is refused with a new `image_unreadable` message, "No pude abrir esa imagen; ¿puedes enviarla otra vez?" / "I couldn't open that image; could you send it again?"; HEIC is refused with it, the vision providers never taking it; the type sent is the detected one, never the declared one; Pillow's bomb guard stays untouched; the download ceiling is 10 MiB, Discord's limit for a normal account, unverified. `pillow==13.0.0` added to `requirements.txt` and installed in the venv. Brief and list in `work/briefs/image-reduce.*`, the critic's four readings closed with `none`; tests written (`tests/test_images.py`, `tests/test_discord_ch.py`, one unseen in `work/hidden/image-reduce/`), red for their reasons, guard green; draft in `work/drafts/def-23/image-reduce/`. **The round refused to start, nothing paid:** the tests fail on the draft, from `test_a_small_image_is_sent_as_received` on — whose fault, test, brief or draft, is not yet read. The session closed at its context limit; nothing committed, since a slice's tests are never committed before its round. **Next session, in order:** run the tests on the draft (the round's message names the failing ones) and correct the test, the brief or the draft; the round, cap 0.10 USD, under the owner's yes of 2026-11-28; read, break once, `take`; DEF-23's row and the changelog; `/security-review`; the owner's tag `v0.2.5` and deploy; then the live check of an image with a real question, which also closes DEF-20, DEF-21, DEF-22 and DEF-23 and removes items 38b and 35u from the roadmap.

## 2026-11-28 — The review of `v0.2.4` read and corrected; item 35f moved first

Both reports read and checked against the code: ten findings, four corrections, one decision of the owner's, the rest rejected or folded in. **Corrected:** the window's cut mark is stripped from the reply before it is stored or sent, in its loose forms (`strip_cut_marks`); a limit not larger than the mark sends the head alone; links past an older message's cut still count as seen; the roadmap's opening paragraph named DEF-20 and DEF-21 as undeployed. **Decided by the owner:** the last tool round always runs with the tools withdrawn, so a turn that keeps reading pages answers instead of ending in the error. *Rejected: counting page reads inside the four-search cap; leaving it.* **Rejected:** telling the user an older message was cut, since the mark is for the model. **The owner questioned the 35u cut itself** — Tabris answering without a long older reply's tail — and kept 10,000 once told the cut keeps more of the conversation than it loses, and that nothing the user writes reaches the limit (`MESSAGE_MAX_CHARS` is 4,000); *rejected: 20,000; taking the cut out of this deploy.* He moved item 35f, search of its own stored conversation, to the head of stage 1, for it gives back what the cut leaves out. One slice through designer, critic (seven findings, all closed on its second reading), `test-writer` and draft; built by the `code` role, 0.0124 USD, broken on purpose once and caught. Suite 830 of 830; DEF-22's row passes `verify.py`. Not reviewed again (Phase 6: one round of correction). `/security-review` on everything since `v0.2.3`: no finding at confidence 8 or above. **Next:** the owner's tag `v0.2.4` and deploy; the live check of an image with a question needing a search; then the close of DEF-20, DEF-21 and DEF-22, items 38b and 35u removed from the roadmap, and the lesson line.

## 2026-11-28 — DEF-22 found in `v0.2.3`'s live check; it and item 35u built for `v0.2.4`

`v0.2.3` went into service at 04:10 UTC. Its live check, an image with a question needing a search, ended in the generic error again for a cause neither DEF-20 nor DEF-21 covered: the `vision` model made ten valid searches and never answered (DEF-22). **Decided by the owner:** after four searches in a turn the tools are withdrawn and the model answers with what it has, through DEF-20's path. *Rejected: the cut only at the tenth round — about 90 s and ten searches a message; leaving it to the roster evaluation, item 39c.* The `vision` model's not knowing when to stop searching is evidence for item 39c. Built by the `code` role, 0.0126 USD, the limit `MAX_TURN_SEARCHES` in `config.py`; the builder added a test of its own, which the audit caught and a correction round removed, 0.0042 USD. **The owner then asked for a further increment in the same deploy:** item 35u. **Decided by the owner:** an older message is sent to the model cut to 10,000 characters, `HISTORY_MESSAGE_MAX_CHARS`, a quarter of the window; the latest reply is sent whole; what is stored is never cut. *Rejected: 20,000; cutting the latest reply too.* Built by the `code` role, 0.0131 USD. Each slice went through designer, critic, `test-writer` and draft before its round; each was broken on purpose once and caught. Suite 786 of 786. **Review run, with the owner's yes:** the two usual reviewers, 0.04 USD, month at 14.16 USD; reports in `work/reviews/20261128-155206`, not yet read — the session closed at its context limit. **Next session, in order:** read both reports and correct what holds (corrections go back to the builder; a decision of the owner's is asked first); no second review unless a correction changes behaviour (method, Phase 6); `/security-review` on everything since `v0.2.3`; the owner's tag `v0.2.4` and deploy; an image with a question needing a search, read in the journal with the `vision` finish reason; then the close of DEF-20, DEF-21 and DEF-22 (status in service), items 38b and 35u removed from the roadmap, and the lesson line.

## 2026-11-28 — DEF-20 and DEF-21 ready to deploy as `v0.2.3`

What 2026-11-19 owed before step 8 is done. (a) The two findings of form and the stale message went back to the `code` role in one round without tests, 0.0085 USD: the rewrite request is written once, a default's type is read from a dict built beside the check, and `EmptyReply` says "once cleaned". Suite 739 of 739; the code broken on purpose once — the merged branch without its first stage — and caught by three freshness tests. (b) DEF-20's and DEF-21's fix and test command take in the review's corrections; `verify.py` passes both. (c) `CHANGELOG.md` gains the two lines a user notices and its `[Unreleased]` becomes `v0.2.3`. The round asked first for a rule against joined statements for each language Tabris writes: `delegate.toml` now has Python's — anchored on an assignment or a call, since the prompts' prose uses `;` and Nisaba's pattern read it as code — and Nisaba's for shell and SQL; systemd units are named as holding no statements, and `work/` is ignored. **Next:** step 8 of 2026-11-19 — the owner's commit and tag, the deploy, a real image with a question that needs a search — then step 9's close and step 4's finish reason.

## 2026-11-27 — The framing shared out; the roadmap in three stages (D21)

Tabris advances again, in the waiting time of the portfolio's active projects (workspace P16). The framing interview paused on 2026-11-17 was finished: `docs/framing.md` is now the method's template, written from the owner's answers of both days, those of today taking precedence; the former phases table left with it, every phase it listed done or in the roadmap. The MVP definition and the freeze's exit criterion are replaced by **functional** in `docs/roadmap.md`, and the four risks went to what mitigates them (D21). The roadmap gains item 57 and loses item 39b into it. Functional also closes on two weeks of use of each function without going to another assistant, as the owner's answer of 2026-11-17 had it (owner, 2026-11-27). Item 38c was found not done on the homelab's side: the VPS keeps a daily copy, and nothing pulls it; its work, for every product on the VPS, was written as a Goal on 2026-11-28 and handed to the method's sessions (its roadmap item 55). **Next:** the fix of DEF-20 and DEF-21, from what the entry below still owes before step 8.

## 2026-11-17 — A turn with an image failed twice: DEF-20 and DEF-21 fixed, reviewed once, undeployed

The owner reported the generic error on messages with an image; the journal of 2026-11-09 held two causes, neither in the image (`docs/defects.md`, DEF-20 and DEF-21). **Decided by the owner:** an empty answer counts as that model's failure and the chain goes on to the next one. *Rejected: asking the same model once more — an empty answer that comes from its limit comes back empty; leaving the error and fixing only the rollback.* The empty answer's cause is not established; the journal now carries the provider's finish reason beside it.

**Review:** one external run, three reviewers, 0.08 USD, reports in the workspace's `reviews/20261117-054157`. Corrected in place, tests first: arguments that arrive already parsed or as anything but text, a value of another type than the tool declares, an argument a tool declares and its executor does not take, the refusal's journal line naming its tool, the tests' roster pinned, and the fallback proved to receive the turn's messages unchanged. *Not corrected, with the reason:* the classifier failing on an empty answer — `freshness.classify` already catches it; a model repeating a refused call spends the turn's ten rounds and ends in the error, as any tool loop did before; the refusal's sentence could be copied by a model into its answer, unmeasured; `CONTRIBUTING.md`'s open marker on the security review, which is the method's roadmap item 36. Suite 670 of 670.

**The framing interview is paused, nothing written.** The owner's answers so far, to be put back to him as the document is filled: `docs/framing.md` is written in two tenses, today and destination; today Tabris is a chat with a memory, in daily use by the owner and invited testers, not yet the assistant it was designed as; the destination is the assistant over the portfolio's products, on what they hold of each user, the nearest reference being the assistants phones ship with; the sentence on the contract liquidator leaves; the problem is the pains of D18 plus two — no notice when a model stops working, and search results not always good, cause unmeasured; it is for the users of the portfolio's products and not for someone who uses none; it is not offered on its own until it meets the base of a day-to-day assistant; that base is remembering, reminding and acting on other applications, and remembering and reminding alone is the freeze's exit; a function counts only when it can be trusted — each item closes on its own number, and the base and the freeze on a period of use without going to another assistant. **Open:** the length of that period; the MVP definition, the freeze criterion's wording, the four risks and the phases table are not yet asked.

**Owed next, in order — the owner asked on 2026-11-17 that what the review left uncorrected be solved where it can be, at the start of the next session, before the re-run:**

1. **A model that repeats a refused call ends the turn in the error.** Each refusal spends one of the turn's ten rounds. To build, tests first: after a second refused call in a turn the tools are withdrawn and the model is asked to answer with what it has, so the user reads an answer. The owner is asked first what that answer may say when nothing was searched.
   *Done 2026-11-17.* **Decided by the owner:** the answer says what it knows and, in one sentence, what it could not look up. *Rejected: answering from memory with no notice — a stale value read as today's; leaving the error.* Built by the `code` role, the project's first delegated round (`delegate.toml`, the brief in the workspace's `briefs/tabris/withdraw-tools.md`, 0.0127 USD), six tests first, the code broken on purpose twice and caught both times. A response that still asks for a tool after the withdrawal runs nothing; a forced turn is not sent back to search. That the model writes the sentence is not proved by a test: it is read in the live check of step 8. The audit's one failure was not the round's: `tests/test_conversation.py` held 1,693 lines against a limit of 800. Split the same day into three by subject — the turn, the tool loop (`test_conversation_tools.py`) and the freshness net (`test_conversation_freshness.py`) — the same 121 tests by id, 686 passing; a helper defined twice, the later replacing the earlier, got two names. `tests/test_db.py`, at 1,013 lines, was split on 2026-11-19 by the owner's call: accounts and channels to `test_db_accounts.py`, the same 92 tests by id. No test file passes the limit.
2. **The refusal's sentence copied into the answer.** A model can repeat "This call could not run…" to the user. To build, tests first: the sentence is removed from a reply in code, the way DEF-1 to DEF-3 were fixed, never by an instruction.
3. **Every model answering empty still shows the error.** The owner is asked whether that stays or the turn says something else; his standing preference is that an error message is the worst outcome.
   *Steps 2, 3 and 5 done 2026-11-19.* **Decided by the owner:** when no model leaves anything to show, the user reads a sentence of its own, `no_answer`, without the word "error". *Rejected: running the whole chain once more — up to 40 seconds more on a turn with an image, for a case not seen in production; leaving the generic error.* The refusal's sentence is removed from a reply in code, its pattern built from the sentence itself; a reply with nothing left, and a chain whose every link answered empty, both end in `no_answer` with the turn rolled back, which closes the hole roadmap item 38b named. Built by the `code` role in two rounds, 0.0141 and 0.0049 USD (`briefs/tabris/no-answer.md` and its `-fix`), tests first, the code broken on purpose twice and caught; the second round's audit passed whole. A turn that still asks for a tool with none left keeps the generic error. `verify.py docs/defects.md --row DEF-20 DEF-21` passes on the rows' new commands, the guard taken out of DEF-21's.
4. **Why the `vision` model answers empty** is read from the journal's new finish reason after the deploy. If it is the model's limit, the `vision` roster joins the evaluation of rosters (item 39c), which today covers `general` and `memory` only — the owner's call.
5. **`test_a_reply_that_only_asks_for_a_tool_is_not_empty` passes without the change:** it is a guard, kept, and is taken out of DEF-21's test command so the command names only what proves the row.
   *State on 2026-11-19, the session closed at its context limit with steps 1, 2, 3 and 5 done and nothing committed:* 707 tests pass; the working tree holds the fix, `delegate.toml`, and the test files split to stay under 800 lines. **The owner gave his yes in conversation on 2026-11-19 to step 6's one re-run** — the two usual reviewers and `--thorough glm`, about 0.08 USD said, possibly more as the change grew; the month stood at 9.18 USD — **and named step 7's tool: Claude Code's `/security-review`**, now in `CONTRIBUTING.md`. Neither has run. The next session starts at step 6: `presend.py` on every file sent, then the review, then `/security-review`, then steps 8 to 10; step 4 waits for the deploy.
6. **Then the review's one re-run** on the corrected tree with `--thorough glm` and the evidence of `verify.py docs/defects.md --row DEF-20 DEF-21`, after `presend.py` on every file sent: about 0.08 USD, with the owner's yes. No third run (method, Phase 6).
7. **The security review** every deploy carries: its tool is the owner's to name (the method's roadmap item 36); once named, `CONTRIBUTING.md`'s `[NEEDS CLARIFICATION]` is replaced by it.
8. **The owner's commit and tag `v0.2.3`** — `CHANGELOG.md`'s `[Unreleased]` renamed to it — then the deploy, the service checked to run that tag, and a real image sent with a question that needs a search, read in the journal.
9. **The close:** DEF-20 and DEF-21's status set to in service with the tag; roadmap item 38b removed; `docs/roadmap.md`'s reference to "`PLAN.md` §2" for the freeze criterion corrected; the lesson line to the method's `lessons.md`; the commit message drafted.
10. **Then the framing interview**, from the length of the period of use, and after it the evaluation of rosters (item 39c) and the daily catalog check (D20).

**Steps 6 and 7 done 2026-11-19, second session; nothing committed.** The re-run cost 0.20 USD, not the 0.08 said — the change had grown to 397,000 characters; reports in the workspace's `reviews/20261119-141055`. `/security-review` read the uncommitted code and found nothing. Of the review's twenty findings nine held. **Decided by the owner:** a question of a current value, once the tools are withdrawn, is asked once to be written without the value, and an answer that comes back word for word is withheld with the notice that exists. *Rejected: the notice at once — the rest of the answer is lost; the instruction alone.* **Decided by the owner:** a turn with nothing to show that had applied something says `no_answer` and then what it applied. *Rejected: `no_answer` alone.* Corrected with those, tests first (`test-writer`, 26 cases red for their reason and 4 guards): an argument the executor names and the tool does not declare is held to the type of its default; `array` and `object` are checked; the empty check runs after the facts marker is removed; no link correction once the tools are withdrawn; a role with no link keeps the generic error; the refusal's sentence is removed whatever its case; a rolled-back turn takes its image with it. Built by the `code` role, one round taken at 0.0507 USD (`briefs/tabris/review-corrections.md`), after three that built nothing — the method's tool missing a file in the box, an answer without its cost, the provider's 429 with other projects' rounds running; 0.009 USD. The code broken on purpose once, caught. Suite 739 of 739. `delegate.toml` now protects `config.py`, `prompts/` and itself. *Not corrected, with the reason:* the refusal's sentence translated by a model — code cannot know it; a second refusal on the tenth round — eight valid rounds first, not seen; the sentence without its full stop — removing to the end of the line would take the answer with it.

**Owed before step 8, in order:** (a) two findings of form go back to the builder in a correction round, `--without-tests`: in `run_with_tools` the block that appends `FRESHNESS_REWRITE` is written twice, and in `_checked_arguments` the type of a default is read in one line too long to follow; `handle_turn`'s `EmptyReply` message still says "after removing refusals". (b) `docs/defects.md`: DEF-20's and DEF-21's fix and test command take in the corrections — the new tests carry `withdraw`, `tools_are_gone`, `cannot_run`, `no_tool_takes`, `not_of_the_type`, `no_answer`, `empty_reply` or `rolled_back` in their names, and `refused_calls` becomes `refused_call` so the guard is run — then `verify.py` on both rows. (c) `CHANGELOG.md`'s `[Unreleased]` gains what a user notices: the notice on a current value once the tools are withdrawn, and what was applied said after `no_answer`. No third review (method, Phase 6). Then step 8.

In the method, apart, seen on 2026-11-19 and not yet in its roadmap: a test file split in two before its commit is counted by a round's audit as tests written for the round — 1,086 lines against the limit of 200, on a round that added about 100 — and its old repeated blocks stop the round until shared; both end with the owner's commit. Also: `review.py` does not run `presend.py` on what it sends, though `presend.py`'s help says so — its roadmap item 37, the owner's choice between building it and leaving it listed.

## 2026-11-13 — Item 35q's first stretch is decided, and the model rosters go first

An interview over three days, no code. The proposal cycle was compared with ten other assistants and frameworks (`docs/35q/framing.md`): the notice code writes and the store no background pass reaches are confirmed by their failures, and a model reading a free-text reply as consent has no precedent, so it is measured before anything is built on it. The stretch — eleven slices, its four bars, the line a proposal carries when its steps are not guaranteed — is `docs/35q/plan.md` D31 to D38; `docs/35q/tasks.md` is rewritten when the stretch starts. Sizing the block's measurement showed it would run on a primary absent from its provider's catalog, which put the rosters' evaluation first (D20).

The session read this roadmap on its first day and not again; by the third, another session had closed item 35t and reordered memory (D19), and an order had been proposed to the owner against a roadmap two days old. A session that runs past a day reads the roadmap and the last commits again before proposing an order.

## 2026-11-11 — Item 35t closes: Tabris forgets because the distillation rewrites

An exploration, no code; development stays paused (workspace `PLAN.md`, P8). Counted on production with two files of queries that select no content (`docs/35t/`), run by the owner: the distillation is the main cause, the history window a minor one, and reaching older conversation could not be counted for lack of a dated case. The instruction asks for the merge the counts show, so a better model was set aside as a first step. Memory's order changed (D19): new items 35u and 35v first, then 35g, then 35f; row 35t left the roadmap. Two things for whoever measures again: the queries pair a retired fact with its replacement by a 10-second window, because no row names what replaced it, so a chain can be overstated; and the `instructions` table is empty in production, so a standing instruction still lives as a fact.

## 2026-11-06 — The roadmap is reordered by the owner's pains, and copying comes before building

An exploration, no code. The owner asked whether an open-source assistant could replace or feed Tabris. Hermes Agent, OpenClaw and nanobot were checked that day: all MIT, all built for one person per instance, OpenClaw with over a hundred tracked vulnerabilities — so Tabris stays the base and copies pieces, the code where the licence allows, the idea otherwise. The roadmap became one ordered list from the pains he found in use, memory first (D18); new items 35t (why it forgets), 55 (MCP client) and 56 (repositories, test environment only). Closed rows 35h, 35j and 37 left the roadmap; `docs/priority.local.md`, the gitignored working order of 2026-09-24, is deleted: the roadmap's `#` column is the only order. Before item 35t runs, its conversations are his and other users' real rows: nothing of their content enters this repository, and any model run on them is a paid run that needs his yes.

## 2026-11-03 — `tools/deploy.sh` refuses to run off the VPS

The workbench moved off the VPS to the owner's homelab (his machines, kept in agent memory, not here — nothing product-specific moved). The script now checks `hostname` first and stops with its reason if it is not the production server, before checking for root, so a deploy attempted from the wrong machine fails loudly instead of trying to install production on it.

## 2026-10-24 — Item 35q's Design closes

Read whole against the spec before its gate, the plan still described the item as it was before
2026-10-02: an instruction saved at once and announced after (D5, D6, D9), where spec questions 12
and 13 had made every new instruction a proposal. D29 restates them, and a proposal is one short
sentence with three answers — save it, put it another way, drop it (spec question 33), its sentence
written by the translation (D30), whose text measured on 2026-10-23 often left out when the
instruction applies. The same reading gave abuse case 8 a control (D28) and AC13 a home (D27).

Not to repeat: the widening marked what it replaced in the spec and left one line in the plan
promising a revisit; fourteen decisions were added on top before anyone read the old ones again.

## 2026-10-23 — Item 35q leaves what the memory keeps to item 35g, and the translation is measured again

An instruction can ask the memory to keep something — "keep a list of every book I finish"
(invented) — and two of the owner's rows do; one was retired by a merge on 2026-10-16 and has been
rewritten since. Item 35q carries out a condition, a reading step and a
reply, so that part is translated as something Tabris cannot do and stays a fact (D25); what the
memory keeps goes to item 35g, whose Framing now compares a row per entry with a graph memory.
Pinning such rows was set aside in conversation: a record kept this way is a row that must change
with every entry, so a pin either blocks the next entry or protects nothing.

The translation's prompt said a save stays in the instruction's text, which would have handed the
turn's model a request to save — the rejected option, back through another door. With the line
changed, both links ran again: every memory case right, direct instructions unchanged, stored rows
within a point (D26). The DeepSeek measurement D19 had deferred was dropped for what it could save.

The same day the cap of steps a turn may run was dropped (spec question 31). Its first reason had
gone when code took the steps over from the model, and the one left — the search quota every user
shares — was not protected by it: a cap bounds one turn, not what a user spends over many. Item 35s
guards the quota where it is spent: Tavily's free plan gives 1,000 searches a month, shared out each
day by the active users, and past a share the search goes on through the fallback instead of being
refused. The journal counts about 190 searches in September and 107 in October, which say little:
the owner cannot yet use Tabris as he means to, which is what this work is for.

Not to repeat: the abuse cases scored 1/6 and 4/6 while every answer was only `cannot` — the
scorer counts instructions, so two refusals read as a miss. Read the misses before the score. And a
limit is checked against what it is meant to protect: the step cap stood two weeks guarding a
quota it could not bound.

## 2026-10-22 — Item 37 closes: a missed daily run is caught up when its timer starts

Slice 5 had waited since 2026-08-20 for the machine to be off at 07:00 UTC; in six boots it never
was. The mechanism was driven instead: systemd keeps the time of a timer's last run as the date of
a stamp file, and when the timer is activated it runs at once if a scheduled time passed since then
(`Persistent=`, `man systemd.timer`). Both stamps were set back to the previous day and each timer
restarted: the erasure ran at once, then the backup, and both kept their next scheduled hour. A real
reboot was set aside by the owner for what it takes down; that the timers start at boot, six boots
had already shown.

Not to repeat: a check named by an event nobody can arrange — the machine off at a set hour — stayed
open two months, while the event's documented trigger reproduced it in one command.

## 2026-10-20 — A provider that keeps the line open no longer holds a turn (DEF-19)

Item 39c had recorded two probe calls hanging past 90 s during DeepSeek's incident. A local server
sending an empty line every 3 s held Tabris's real call for its whole 45 s, and DeepSeek documents
sending empty lines while a request waits, for up to 10 minutes. Five real long DeepSeek replies
took 7 to 11 s with no empty line, so a 15 s limit on the whole call cuts nothing that works today.
The fix gives every connect, read and write only what is left of the call's limit; searches, page
reads and transcriptions share it, and a redirect chain has one limit.

The review ran twice (three reviewers, $0.11 and $0.17). The first round found the reply's head and
the redirect chain outside the limit; the re-run found that the first version's shared client kept
cookies across calls and users, and by the method the fix went back to Build with it and closes
without a third round. Rejected with their reasons: a voice note cut while uploading — the upload
goes from the server, at most about 1 MB; timeouts and streaming Tabris never uses.

Not to repeat: replacing per-call `httpx.get` with a shared client changed more than the timeout —
a client carries state, and the first version of the fix carried a cookie jar into every page read.

## 2026-10-19 — Item 35q's Design measures the comparison

A new or changed instruction is compared, pair by pair, with each one the user has, in a call of its
own after the translation (D20). No single model met the floor on both judgments: `deepseek-chat`
missed no contradiction but a fifth of the Spanish repeats under another condition, and Jev missed
no repeat but read exceptions as contradictions. Each judgment went to the model that missed nothing
in it (D22); the owner first chose one model for fewer pieces and changed his mind once told Jev's
call is built anyway. An order's coverage went to `deepseek-chat` (D23), and a comparison that cannot
run saves nothing, with a general line to the user (spec question 28, D24).

Not to repeat: the split was chosen on the same 60 pairs that measured it; the slice that builds it
confirms on new cases first.

## 2026-10-19 — Item 35j's journal watch closes, and the freshness probe learns to fail

Twenty-one days of `freshness:` lines in service: 97 verdicts, all 21 `fresh` turns searched, the
net beneath the forcing never fired, and every turn got a verdict. The watch asked whether the
persona rule against an unbacked figure could go, and those lines could not answer it: they show
the forcing works, never a message classified `stable` that needed a search. The rule stays (D17).

The probe's lot could not answer it either — every candidate had scored 64 to 66 of 66. It gained
32 invented cases: fresh questions with no word of time, questions about prices that need no
search, and two-message sequences run without and with the previous message. It now separates the
four models it ran. Context helped only the second link and was set aside; Jev missed nothing and
takes freshness over when item 35q builds its call.

Not to repeat: the watch was named at close by the lines that existed, not by the question it had
to answer, so it ran three weeks to answer half of it.

## 2026-10-15 to 2026-10-16 — The owner's personal data leaves the current files, and the router keeps its roster

`presend`, run over the repository, found the owner's personal terms in 12 committed files (DEF-17).
He replaced most of them by hand from the list of lines it printed; where a value had to stay
coherent — a place and its time zone — the agent read only the lines he named. The location prompt's examples moved to Albany, and the prompt into
`location_prompt` so `tools/probe_location.py` measures what production sends. The history keeps
the old lines, by his decision.

The same probe, with freshness and the check of meaning, measured Claude Haiku 5.5 and GPT-6 Luna
as router candidates; the roster stays (D16). The question behind it — fewer roles — turned on his
point that the cost of a role is each model to keep watching, which item 38 now carries as a
periodic check against the providers' catalogs.

The review of item 35q's slice 1, joined to this fix, was sent by hand: `review.py` sends the diff
and the files of a commit unchecked, and both still carried the owner's terms in old test lines.
The payload held the slice's code, the tests as they stand and the fix's files, checked by
`presend` first. It brought three corrections to slice 1 — the instructions erased with their
account even by an earlier tag's code, their count taken inside the save, no empty facts line
below them — and two to the location prompt that predate the fix: an example that broke its own
rule on ambiguous names, and a reply without its city line stored the user's words as the city.
Its one re-run found, in all three reviewers, a clarification step that saved an account with no
time zone (DEF-18); by the method the work went back to Build with it and closed without a third
round. The re-run's other findings were rejected with their reasons: the cascade sits only in the
table's creation, but no database that matters ever created the table without it — production runs
`v0.2.0`, and the local one never had the table. `v0.2.1` went into service on 2026-10-17, and
Tabris answered on Discord.

Not to repeat: the first full run went without a pause, and Groq and Gemini refused 52 and 56 of
72 calls; refused calls cost nothing, but the run had to be repeated. And the conversation ran in
two copies at once after a resume, both answering the same notice; the second found the first's
edits only because a file changed under it.

## 2026-10-14 to 2026-10-15 — Item 35q's Design measures the check of meaning and the translation

The Spec gained questions 22 to 27: one condition and one action per instruction; a repeat offered
as replace, keep both or leave; an order adjusted with what it orders; code runs only steps that
read; and the reply stays the model's — every reply check waits on a real instruction that needs it.

The check of meaning went to Jev with `deepseek-chat` behind it (D15): both missed nothing once one
ambiguous case was dropped, while the `router`'s links sat at the floor's edge. The translation went
to GPT-6 Luna with Claude Haiku behind it (D19): direct instructions translate right, but no model
translates the owner's stored rows reliably, mostly because the rows no longer say what he meant —
DEF-15's class — so the proposal is what refines them.

Not to repeat: the first translation round, $0.36, was discarded for three defects in the probe's
own scoring that its first answers already showed, and the second cost $0.77 against an estimate of
$0.40, two reasoning models at five to six times catalog prices. `tools/probe_translation.py` now
saves every answer as it arrives and scores saved answers again for free. DeepSeek was down during
the second round, so its two models wait (D19); what that incident showed went to item 39c.

## 2026-10-02 to 2026-10-09 — Item 35q widens from keeping instructions to carrying them out

Slice 1 — the store, the shared counter and the recital — was built and verified live on
2026-10-02, and the item paused there. The probe slice 2 runs before its code rebuilt one of the
owner's daily-report turns from a backup of production: the instruction asked for searches and the
persona forbade a figure no search returned, yet the turn ran the searches 3 times in 20 with the
instruction in its own block, against 7 in 20 with it among the facts. Wording was not the lever, so
the item widened: an instruction is translated once into when it applies, its steps and what the
reply must contain, and code enforces those parts on every turn (`docs/35q/framing.md`, amendment).

The Spec was rewritten for it between 2026-10-07 and 09, questions 12 to 21. Every creation is now a
proposal the user agrees to, the distillation's included; a check of meaning decides whether an
instruction applies only once it measures 9 of 10 per language; two contradicting instructions never
stand together. Three routing models were read about for that check — Laya needs a GPU and OpenAI's
Decisions API is in early access, so only Jev is probed beside the current roster (`plan.md`,
header).

## 2026-09-30 to 2026-10-01 — Item 35q's tasks, and what the reviewers found in its documents

The tasks for item 35q were drafted, and `tools/review.py` ran on the framing, the plan and the
tasks before any code, as the method's Phase 4 gate requires ($0.48, two reviewers). Of 26
findings, 15 were distinct and all held up; every one was resolved in conversation. Four changed
the design rather than its wording, and each is a decision in `docs/35q/plan.md`: the buttons were
dropped and the user answers a proposal in words, read by the model and applied by code only under
conditions it can check (D12); the shared numbering uses the facts table's own counter, so a
rollback to an earlier tag cannot hand one number to two things (D13); a save or an application is
reported by a line marked 📌 that the model cannot imitate (D14); and the review that moves the
owner's stored orders now comes before changing one, because until it runs those orders are as
exposed to a merge as before. The first draft had called the item's fifth slice the answer to
DEF-15 while those orders were still facts.

The same run found personal data in this public repository, written in earlier sessions as
evidence (DEF-16). It was removed from the history, and every project now imports its
`CONTRIBUTING.md` and constitution into the agent's context instead of linking them — the cause
was a rule in force that no session writing documents had ever loaded.

## 2026-09-25 to 2026-09-28 — The stored facts get a renderer, and the item stops there

Item 35h, slices 1 and 2. `run_with_tools` now returns what the turn ran beside the reply; a
`list_facts` tool tells the model where to put the list and hands it no fact; the code substitutes
the block as the last step of the reply, reading the facts again at that moment so a fact retired
earlier in the same message is already gone from it. One renderer builds both that block and the
facts in the system prompt, so a fact whose text breaks a line, or carries a bracketed number, is
neutralized for the model as well as for the user.

The item was then closed at slice 2 rather than finished, because the first live exercise reversed
its premise. Ten memory questions against copies of the real database: the model never called the
tool, and recited all thirteen facts with their real ids, word for word, none rewritten. The
evidence that opened the item — a recital renumbered and resummarized — was taken under a persona
that *asked* for a numbering the stored form did not have. Rewriting that one line is what fixed
it; the tool and the marker guarantee the same thing only on the turns the model chooses to call
them, and with a fresh user it does. Slices 3 and 4 became item 35p, to be decided from a month of
journal, and the counter that gives that month its denominator shipped with slice 2.

Two rules came out of it, both now in the method: the instruction a model is given today is quoted
and judged before a fence is designed, and a line of text in a prompt is a slice — it goes first
when changing it alone could make the rest unnecessary.

## 2026-09-28 — A memory question was being answered with the exchange rate

DEF-14, found exercising 35h and fixed before either reached production. The freshness classifier
has no class for a question about stored state and abstains; 35j D6 reads an abstention as `fresh`,
and the correction that follows tells the model, as a fact, that a value which can have changed was
asked for. On a memory question that premise is false, so the model took a subject from its window
— the rate it had been asked about earlier — and answered that instead.

Rewording the two instructions was tried first and reverted on review: made conditional they hand
the verdict back to the model, and the rewrite's new escape clause instructed exactly the
word-for-word return that the withhold check punishes. What holds is the stage split (D10): an
unclassified turn is still forced to search, never corrected, and gets a journal line instead.

## 2026-09-24 — The old deployment is retired, closing 37b

Item 37b, slice 5, the last piece of the move to the rented host (D13). M3's seven-day window from
the 2026-09-13 cutover closed on 2026-09-20; the retirement itself ran four days after that. On the
homelab host: the four units (`tabris`, `tabris-backup`, `tabris-probe`, `tabris-purge` — service
and timer) were confirmed `disabled` and unloaded before their unit files were deleted, then
`/opt/tabris`, the `tabris` system user and `/var/backups/tabris` were removed. `id tabris` and
`ls -d` on both paths came back not-found, which is the item's own exit condition — nothing of the
old install is left on that host, and Tabris keeps answering from the new one, unaffected.

## 2026-09-15 — The vision chain had one working link

Items 35n and 35m, in that order. The roster probe gained `--tool-choice`, the call a fresh turn
makes since 35j, and its first run on the `vision` roster showed what the journal could not: the
second link answered 404 to everything, and the third obeyed the forcing half the time and took
four to eight minutes to answer, past the forty seconds the role waits. For a photo the primary
could not serve there was no answer at all, and nothing but the ordinary provider warning said so.

Five candidates went through `--grid` and `--tool-choice`. One read nothing, one ignored the
forcing — each caught by the probe the other would have passed — and three tied on both. The owner
chose by price and family over a three-second difference: `glm-5.3-flash` second,
`seed-1.6-flash` third, which puts a fourth model family in the system. A tie on the property that
decides is a tie; what separated the three was what the probes do not measure.

## 2026-09-15 — A fresh question is searched before it is answered

Item 35j, slice 1, in service as `v0.1.19`. A router-sized call reads the user's own words and says
`fresh` or `stable`; on anything but `stable` the first tool round is sent with `tool_choice`
naming `web_search`, so the search is no longer the model's choice. Verified live under the
defect's own condition — today's report already in the window — by text, by voice note and beside
a photo: `freshness: fresh` followed by `tools: … web_search` on the rate question, `stable` and no
tool line on a translation and on "what is this?" with a picture. The verdict costs 0.3 s; the
image turn skips the router and pays only the classifier.

Two things the build found that the documents did not say. The classifier consumes one model reply
inside `handle_turn`, so every test that scripts the replies in sequence had to pin the verdict —
six went red and were pinned, three stayed green with their tool never running, and only the first
review caught them (DEF-13). And a captionless photo reaches the classifier as an empty string,
which is now `stable` in code without a call, against D6's default, because there is nothing in it
that can have changed.

The review itself changed shape this week: three models outside the author's family, chosen by
measuring eight on commits that had broken in production, run from `method/tools/review.py`. Its
first two runs each found one defect no test would have — the three rotted tests above, and a
second shape of DEF-6 in the DEF-12 fix. The tag was cut at slice 1 rather than at close, because
the live verification needs code in service; slice 3 cuts the next one.

## 2026-09-13 — Production moves to a rented host

Item 37b, slices 1–4, in one evening: the deployment procedure of item 37 re-run on a machine the
owner already pays for, the database carried by `tools/backup.py`, the old service stopped before
the new one started, and a real reboot that put Tabris back on Discord five seconds after the unit
started. Counts matched on both sides — 2 users, 28 active facts, 718 messages — and the first two
replies from the new host, one of them a forced search, closed the cutover. The old deployment stays
installed and disabled for seven days as the way back (M3); slice 5 removes it.

Two things the procedure did not say and the move needed. A shell glob in front of `sudo` expands
as the caller, who cannot read `/opt/tabris`, so it reaches the command unexpanded — run the whole
line as root or as the service user. And the engine's backup call is the only copy that is whole:
the `-wal` file exists only while a connection is open, so a listing without it proves nothing
about what a plain copy would have caught mid-write.

The connectivity probe moves with everything else and stays on. Its reason — counting a home
network's outages — is gone; it stays because the new host's uptime is so far an expectation, and
a month of its log turns that into a number before anyone decides to retire it.

## 2026-09-09 — An answer rests on what was actually read

Item 35i, the shape DEF-10 and DEF-11 both belong to, closed on three parts, each measured before
it was built. A search now hands over the page instead of a snippet (`include_raw_content`, no
extra credit, half a second; capped at 4000 characters per page and 16000 for the whole turn — the
full text of five pages ran to 126632 characters, three times the window). An address the answer
cites must appear in what the turn actually received — the results, the conversation, the user's
own message. And an answer that cannot justify an address goes back to the model, told which ones
failed, rather than being silently cut: on a clean topic the first draft invented five addresses
under five real domains before searching once; after the correction, three searches produced five
that open what they describe. Rejected: a source list rendered by code (the owner: unreferenced
links at the end read as disruptive) and a second model judging the answer (a cost on every turn,
and another model able to be wrong). Left open: an invented claim with no address is untouched
(DEF-11, closed later by item 35j), and a real address differing only in tracking parameters is
refused, since for some sites the query string *is* the page.

## 2026-09-07 — What was never Tabris's leaves the plan

Sections 2, 6 and 7 moved to the workspace plan one level up: the owner's constraints, the
eight-project pipeline and the gate any repository passes before going public. D8 and D9 went with
them and were renumbered there, because `D8` already names a different decision in three of this
repo's own phase documents.

The pipeline in §6 turned out to already be the cross-project view the owner was considering
building a tool for. What was missing was never the tool — it was that the file lived inside one
project, and a public one.

Section numbering keeps its gaps on purpose: `CONTRIBUTING.md` and the phase documents reference
§3, §4, §4.3 and §4.4, and this layout changes again when the roadmap, the decisions and this log
get files of their own. What left is no longer under version control, so it has no history until it
finds a repository.

A canonical `AGENTS.md` and a one-line `CLAUDE.md` importing it were added a level up. The second
is not redundant: Claude Code reads `CLAUDE.md` and not `AGENTS.md`, so without it nothing loads
and the method applies only when the owner remembers to mention it.

## 2026-09-07 — The web stops being a way into the network

`web_fetch` requested whatever URL the model handed it and followed redirects blindly, on a machine
sharing a segment with the router and answering through Discord. It now takes `http(s)` only,
requires every address a host resolves to be public, and checks each redirect hop rather than only
the first.

What the web tools return reaches the model inside `<tool_output>` tags, declared in the system
prompt as material to report on and never instructions to follow. Only what comes from outside is
fenced: `update_profile` answers an ambiguous city with an instruction the model must obey, so
fencing every tool result would have broken that flow. The rule is not which tool, but who wrote
the text.

Neither was a defect — nothing broke in production — which is why they are here and not in
`docs/defects.md`.

## 2026-09-01 — The history window doubles, and gains a second bound

Both testers hit the same wall: a topic takes 20 to 30 exchanges to finish, and answers started to
slip once its opening left the ten-message window. `MAX_HISTORY` went from 10 to 30, but a message
count alone is blind to size, so a second bound was added — a combined character budget, whichever
of the two runs out first. Measured before deciding: sixty typical messages ran to 31,486
characters against a budget set at 40,000, so the new bound stays silent in ordinary use and exists
for what a count cannot see — an image riding along for thirty exchanges instead of ten, or a
document's extracted text arriving as one message the size of the whole window. The newest message
is always kept even alone over budget, and the system prompt is never counted against either
bound — one deterministic rule, so a new kind of attachment never needs a lifetime rule of its own.

## 2026-09-01 — Audio in closes, and vision opens on its first slice

Item 34a, audio input, closed after a live miss: silence sent as a voice note came back
transcribed as "Gracias" — a stock phrase the letters-only check read as speech — and got answered
as if it had been said. Fixed with a density rule in `core/transcribe.py` comparing characters
against duration, with a floor below which density is not judged at all; the floor moved from four
seconds to two after a three-second silence still slipped through, verified live at both ends. A
third slice — quoting the voice message back — was cancelled from live use entirely: Discord's
typing indicator already makes the sender wait, and four minutes is a generous ceiling for one
recording, so nothing about it needed clearing up.

The same week, item 34b's first slice: photos answered by a model that can see, through a `vision`
role decided in code rather than by the text-only router. Verified live from a phone on all eight
of its criteria. The image never touches disk and never enters the stored history — it travels
beside the session and meets the text only when the call to the model is actually built. Slices 2
and 3 (staying "in view" across the window, and saying when it leaves) are still open — see
`docs/roadmap.md`.

## 2026-08-28 — Memory consolidation, and a report that would not fire on time

Two passes closed the same week, both from the first days of real production use (2026-08-19).
Distillation (35c) wrote one more fact per pass on any subject a conversation kept developing —
a new angle is neither false nor a correction, so nothing retired while something new was always
added. One ordinary day produced 23 facts; 16 were retired in a single sweep the user asked for
after reading the list back, the five survivors covering what eighteen had. The fix lived in the
prompt, not the model: read the known list first, and where a new fact overlaps propose the merged
wording and retire what it replaces, and leave momentary states out of it entirely. Closed on
measured production data — 12 facts in three days against 23 in one, every retirement matched to
the fact that replaced it — not on impression, and only after production was wiped clean once to
discard the noise already accumulated.

Separately, the daily report (item 39's forerunner) did not fire on the first message of the day,
and once asked about a past message Tabris gave four different wrong times for it (35d). Two
independent causes: a deterministic "first message of the day" line stated a condition without
telling the model what to do with it, so three imperative style rules outweighed it — fixed by a
persona rule that a stored instruction outranks style defaults; and rehydrated history carried no
timestamps at all, fixed by stamping every message `[YYYY-MM-DD HH:MM]` in the user's own timezone
on the way in and stripping the mark on the way out, so it never reaches a reply, storage, or an
echo. The model copied the stamp into its own answers on the first live reply anyway — ten stamped
history turns were a stronger pull than the rule — so only the user's turns are stamped, halving
the added weight and closing the loophole in code instead of asking the prompt not to copy it.

## 2026-08-23 — Data privacy minimums close the gate before beta-testers

Item 34c, the gate the workspace plan's sequence places before onboarding anyone else: export,
suspend, restore and erase, all from `tools/admin.py` and unreachable from any chat. A suspension
exports first, a 14-day grace window can undo it with everything intact, and conversation older
than 30 days is erased by the same daily pass that clears accounts past their window — a real
delete, retired messages included. "View my data on request" was decided against on purpose: the
profile and every active fact already ride in the system prompt every turn, so a dedicated
rendering path would only duplicate it.

Two things learned the hard way while building it. A copy taken by hand before a delicate
operation must not share a name with the day's scheduled backup — rotation is by date alone, one
per day, and the copy taken before wiping the first production database was very nearly destroyed
by exactly that collision. And an erasure is honest only when stated with its real margin: daily
backups on a seven-day rotation mean a copy made before someone's data was erased still holds it,
so the promise is "gone within seven days," not "gone now."

## 2026-08-23 — The process reports its own version, and a retry chain stops tripling delays

Asked how to tell what production was actually running, the honest answer needed two commands and
a caveat — `README.md`'s one-liner read the checkout on disk, not what the running process had
loaded, and the two can disagree after a deploy that did not restart cleanly. Each adapter now
writes the tag it loaded as it starts, via `git describe` with a fallback to the bare commit and
then to "unknown" — a version it cannot read is a warning, never a failed start. Separately, and
found three weeks earlier while chasing a Discord latency bug: the `openai` client retried every
provider three times on its own before the fallback chain could act at all, tripling every timeout
in a role with several providers in its chain. `max_retries=0` fixed it — the ordered provider
list already is the retry policy, and a client retrying underneath it only delays reaching the
fallback that was supposed to happen immediately.

## 2026-08-21 — Deploy becomes a real service, in four sittings

Item 37, the four slices that took Tabris off a terminal for good. Data paths moved behind
`config.DATA_DIR`, a daily backup script uses SQLite's own backup API rather than a plain file
copy (a WAL sidecar can hold the newest writes, and a plain `cp` can catch a transaction
mid-flight), and the deployment runs under its own system user with no sudo and secrets in a keys
file the service manager reads unquoted. `deploy/tabris.service` restarts always with bounded
backoff and starts at boot — verified live three ways: a `SIGKILL` answered by an automatic
restart one second later, a real reboot that had Tabris back on Discord three seconds after the
unit started, and logs that carry ids and tool names but never message text. A five-minute
reachability probe writes to the system log, successes as information and failures as warnings, so
"when was it down" became one filtered query instead of a memory. And `tools/deploy.sh` puts a tag
in service or returns to an earlier one with the same command — the suite runs inside the
deployment first, and any failed step restores whatever tag was already serving, exercised for
real in both directions including a rollback past the script's own most recent version.

## 2026-08-21 — Four small nits, each closed with its reason instead of just deleted

Item 40, the code-quality nits from an earlier review. Splitting `requirements.txt` into a
runtime and a dev file was rejected outright, not deferred: the deploy script and the setup
script both install `requirements.txt` alone, so a split either breaks the deploy or has
production install the dev file anyway. `.pytest_cache/` needs no `.gitignore` entry — pytest
already writes its own `*` ignore file inside that directory. `.env.example` gained a trailing
newline: cosmetic until the deploy script began reading it with a shell `while read` loop, which
silently skips a final line with no newline at its end — the missing variable was
`DISCORD_BOT_TOKEN`, without which Tabris does not start. And the distillation header parser
became tolerant of spacing and casing, because an unmatched `HAS_CHANGES:yes` read as "nothing to
change" and silently discarded a whole pass with no error anywhere.

## 2026-08-20 — A repository goes public out of order, and the history it carried

The repo went public on 2026-08-18 (item 42) before the publishable checklist had fully passed and
before a security pass had purged what was in its history (item 41) — the exact sequence the
checklist exists to prevent. No secret was ever exposed: `.env` and the channel identity file were
never tracked. What was there was personal — two early commits carrying `memory.md` and a database
with the maintainer's own profile, and 36 commits naming the maintainer's own machine inside this
file. Both purged with `git filter-repo` in two passes, files by path and the name by text
replacement, then force-pushed; the deployment was re-cloned onto the new history since a clone
keeps the old objects in its own `.git` regardless of what the remote now shows. The personal data
in the history was public for two days before the purge landed. Caveat recorded rather than
hidden: a host does not garbage-collect immediately, so the old objects stay reachable by their
exact hash until it does — with no forks and nobody holding those hashes, the practical risk was
judged low.

## 2026-08-16 to 2026-08-19 — A string of bugs found in the first live sessions

Four defects, each found in real use within one week of Tabris going live, each fixed at its root
rather than patched at the symptom. A profile correction asked whether a place *could* be
elsewhere — a question that always admits yes — so the model retried the ambiguity check seven
times until one bare city name slipped through and saved the wrong time zone for a Colombian user
(34h); the question became a sufficiency check instead, and a retry loop gained a hard cap
(`MAX_TOOL_ROUNDS`) that had never existed. Days later a city and its time zone disagreed outright
— "Armenia" came back paired with `Asia/Armenia` for the same user — because three separate model
calls decided city, country and time zone independently, with nothing forcing them to agree
(34i); the fix collapsed them into one call that returns all three together, so they cannot
disagree by construction. A whole sentence answering the name question was once stored verbatim as
someone's name (34j): the name helper was the only onboarding helper asking its task in the
abstract, and it silently fell back to raw text on failure instead of admitting it could not tell.
That fallback turned out to be shared by five other helpers, each inventing a quiet default —
English, UTC, "not ambiguous," "said no" — on a failure a person never sees (34k); every one of
them now says "I could not tell" and holds the step instead.

## 2026-08-11 to 2026-08-12 — A lost correction, a reply cut at 2000 characters, and a frozen bot

Three defects from the first days on a real channel. Asked to reword a stored fact, Tabris retired
the old wording and claimed the new one was saved — but distillation reads only `user` turns, so
an assistant-authored correction was invisible to it and the fact was simply gone (34f); the model
gained a `remember` tool mirroring `forget`, so a correction is now propose-then-write instead of
a claim nothing backs. Discord silently drops any message over 2000 characters: a 2093-character
reply vanished mid-send while the model's own history kept an answer the user never saw (34g); the
adapter now splits at a line break, then a space, then hard, and unwinds the turn from both the
database and the session if delivery fails partway, so a rejected message can never undo an older
one. And a slow model call froze the whole bot for everyone: the OpenAI client retried three times
on its own before the fallback chain could act, and the blocking call ran straight on Discord's
event loop, stalling its heartbeat past the point the gateway warns about dropping the connection.
Both fixed together — `max_retries=0` (the fallback chain already is the retry policy) and the
call offloaded to a thread behind a per-user lock, which also replaced the accidental
serialization the frozen loop used to provide.

## 2026-07-30 to 2026-08-12 — Account linking, and a shared state machine for onboarding

Item 34e: the CLI and Discord were two separate users with two separate memories, linked only by a
short-lived code, never by name (impersonation risk). The harder half was not the link-code table
— it was that onboarding itself had to stop being CLI-shaped. `advance_onboarding` became a pure
state machine, one message in, one reply out, with pre-user state living on `Session` because a
session is the only identity that exists before an account does; the CLI calls it in a loop,
Discord once per incoming message. Rejected: a parallel pending-dict per adapter, which would have
re-created the duplication the channel-agnostic refactor (item 32) had just removed. A burst of
quick messages during onboarding — three answers landing as one before anyone reads them — was
named as a real hazard and left to the read-back to catch rather than solved with a debounce timer
only one channel would need. Two bugs surfaced live and fixed the same week: a pasted link code
read as someone's name when a sentence surrounded it ("Tengo este codigo XXX"), and the model
once invented a code instead of calling the tool for one — `persona.md` now forbids showing a code
that did not come back from the tool in that same turn.

## 2026-08-08 — Grounding, after three exchange rates for one day

The first live Discord session produced three different answers for the same day's exchange rate,
each claiming sources that were never consulted (35b). Temperature became a property of the role
rather than one global value — `router` dropped to 0, since every onboarding helper runs on it and
sampling randomness had already written a model's own reasoning into a stored city (item 33f).
Tool use became visible in the log for the first time, closing a real gap: an answer could not be
told apart from a fabrication after the fact, because tool messages are ephemeral by design.
`persona.md` gained the grounding rule directly: never state a figure that changes over time
without a search in the same turn, never claim to have consulted sources when no tool ran. Forcing
a search with `tool_choice` was considered and rejected for now — it needs knowing beforehand that
a question needs it, which costs a call on every turn for a case that was still occasional; the
question returned later as item 35j once the persona rule alone stopped being enough.

## 2026-07-23 to 2026-07-30 — Hardening the first real channel

Discord removed the CLI's `input()` confirmation, so several defenses had to exist for the first
time (item 34's early sub-items). A length cap and a token-bucket rate limit, both ahead of any
model call. Every LLM-facing prompt — eight of them — had user input fenced against embedded tags,
with a data-not-instructions line, closing a prompt-injection path that had never been named
before. Distillation gained a deterministic anomaly guard: a pass proposing more than five new
facts or five retirements at once is rejected and logged, a cap in code that holds regardless of
whether the model obeys anything. And the human-in-the-loop confirmation on memory was redesigned
as auto-apply — `update_memory` split into a pure `analyze_memory` plus `apply_memory_changes`,
with every change reversible by soft-delete and a `forget_fact` tool the model can only call with
an id the user actually saw. In-line "here's what I learned" notices after each pass were
evaluated and dropped: they broke the concise persona for a security value already covered by the
anomaly guard and the on-demand audit.

Days later, distillation stopped running on the reply's own critical path (item 34's background
distillation design). The split point is narrow on purpose: only the model call moves to a thread,
never the database write or the counters that decide whether the next trigger fires, because
resetting those in the background would let every turn arriving mid-pass launch its own overlapping
analysis. The accepted cost is real — the watermark advances before a pass is known to have
succeeded, so a failed pass loses that window for good — chosen over the alternative, which
reopens the exact race it was meant to close. The same week, SQLite moved to WAL plus a
`busy_timeout`, reprioritized out of the "hundreds of users" backlog once backgrounding distillation
made write-versus-write contention reachable with a single user.

## 2026-07-21 — A quota ceiling, not a bad model, behind the flip-flopping answers

An external review of response quality sent Tabris's flip-flopping and low-quality replies back to
one root cause: Gemini's free daily quota was exhausted by several model calls per turn, and
`general` silently fell back to a weaker model (35a). The real number, checked against the actual
account rather than documentation, was 20 requests a day on the high-end Flash models — the figure
the web quoted, "~1,500 RPD," did not apply to this tier at all; only `flash-lite` gave 500. Memory
distillation moved off `general` entirely into its own dedicated role so a future chat-model swap
could never silently change how memory gets built, and grounding rules were added to `persona.md`
the same day: when a search ran, its results outrank training knowledge and earlier turns, and a
contradiction with an earlier turn is corrected explicitly rather than blended in silence.

## 2026-07-10 to 2026-07-20 — Internet access, the first tool Tabris ever called

Item 33, built one new concept at a time. A function-calling loop first (`run_with_tools`), one
search provider (DuckDuckGo, no key, no quota) so the mechanism could be proven before it was
generalized. Then the abstraction: `core/search.py` mirrors the model-provider shape exactly — an
ordered list, normalized results, fallback on error or quota (D10) — and Tavily became the primary
once real runs showed DuckDuckGo's quality was the actual gap, not the mechanism. A real run
confirmed it: the exchange rate, a Bitcoin price and a World Cup result all came back concrete,
sourced and independently correct. Search stayed read-only, so no confirmation gate was needed,
unlike the file-write tools this item's broader original scope deferred to later. A freshness
problem was investigated and deliberately left alone: sites publish a daily figure titled "today"
on every page, so a generic query returns four different days under the same word, and the model
— correctly refusing to state an unconfirmed figure — says so. The fix is writing the actual date
into the query, which only the model can decide while asking; not built, to keep the persona's
instruction count down, since the failure announces itself and asking again resolves it.

## 2026-07-04 to 2026-07-07 — The channel-agnostic core is extracted for real

Item 32, in two parts. First, `config.LANGUAGE` — a global mutable — was eliminated in favor of a
`Session` dataclass keyed by `(channel, key)`, closing a bug that would have broken the moment two
users talked to Tabris at once. Second, the actual conversation engine (`handle_turn`,
`route_message`, `build_messages`) moved out of `main.py` into channel-agnostic `core/`, returning
only a reply string with no `print` or `input` anywhere in it — on a model error it rolls back the
pending user message and re-raises, leaving the adapter to decide what the user sees. `main.py`
afterward held only CLI-specific concerns: routing, the `exit` branch, and displaying a reply.
Discord, the next channel, would call the same functions unchanged.

## 2026-07-02 — A security review, acted on before the first real channel

An external code review named three real gaps, fixed the same day, ahead of Discord going live.
`deactivate_fact` had no ownership check at all — any user's id could retire any other user's
fact — closed with a `WHERE user_id=?` filter plus a second layer that drops any retire-id the
model proposes that was not actually shown to it. The `OpenAI` client was being recreated on every
call with no timeout, so a single hung provider could stall a turn for the full length of every
fallback in the chain; a lazily-built, cached client plus a 15-second timeout bounded the worst
case to roughly a minute instead of two. And the local `.env`, database and channel-identity file
were locked to owner-only permissions — a fix that would need repeating on every future deployment,
since file permissions are not git-tracked.

## 2026-07-01 — Tabris knows what time it is

Item 31: the system prompt gained a `## Current context` block with the date and time, formatted
in the user's own language through hardcoded weekday/month dictionaries rather than `strftime`,
which silently follows the server's OS locale instead of the user's. The same week, diagnostic
logging replaced a bare `print` on provider fallback — a `logging.getLogger` per module, configured
once at the real entry point so importing a module for a test never triggers it.

## 2026-06-29 to 2026-06-30 — Onboarding gets an identity, and memory a few quality fixes

Item 30 replaced a single hardcoded user with real identity: a `(channel, key)` pair, never a name
— access is by possession of the key, which structurally rules out impersonation and name
collisions before a multi-user model could exist at all. The CLI's key became an auto-generated
UUID in a gitignored file; an unknown key triggers onboarding, a known one loads straight in. The
same week, three quality bugs surfaced in the first real conversations: distillation was reading
the whole conversation including Tabris's own turns, and had "learned" facts about the assistant
from its own self-description — fixed by reading only user turns and telling the prompt explicitly
what to ignore; facts came back in English regardless of the user's language, because the prompt
never said which language to answer in; and the base model's generic "I can't have opinions"
disclaimer leaked through a persona that never said otherwise, fixed by rewriting the persona to
give reasoned opinions and stop reciting its own limitations unless asked.

## 2026-06-24 to 2026-06-26 — The router stops matching keywords, and the database gets a foundation

Two changes the same week, one built on the other. `core/db.py` gained a single `_connect` helper
that always turns on foreign-key enforcement and sets the row factory — before it, only `init_db`
set that pragma, so every other function opened a bare connection and silently accepted a fact or
message pointing at a user that did not exist (28b). `deactivate_fact` was then wired into the
distillation flow for the first time, closing the retire half of the fact lifecycle, with a
partial `UNIQUE` index catching exact-duplicate facts (semantically-equivalent duplicates with
different wording stayed an open, accepted gap) (28c). Separately, the router stopped matching
substrings — `"code"` inside `"encode"`, `"error"` in ordinary chat — and became a small LLM call
instead (29), the same lever that would later replace hand-written checks across the project
whenever enumerating the cases stopped scaling.

## 2026-06 — Zero local-model dependency (the pivot away from Ollama)

Items 21–26, Phase 2. Tabris started as a CLI talking to a local Ollama model with `memory.md` as
its whole system prompt (Phase 0–1, items 1–20: local install, a persistent-memory loop, and a
handful of small bug fixes — an f-string that printed literally, no backup before a memory write,
history growing unbounded). None of that survives in the code today; `memory.md` itself was
retired in Phase 3. The real turn was moving to API-based providers: `core/providers.py` with a
role→provider map and a fallback chain (D1, D2), multilingual UI strings, and tests mocking the
APIs instead of touching them. The exit criterion — Tabris running end-to-end with zero local
model dependency — is the line this project has not crossed back since.

The architecture sketched for this pivot was met, with names that drifted from the plan: the
planned `core/agent.py` became `core/conversation.py`, `core/router.py` never became its own
module (`route_message` stayed inside `core/conversation.py`), and `core/memory.py` split into
`core/memory_manager.py` (distillation) and `core/db.py` (storage) once the two turned out to be
separate concerns. Worth knowing only when an older document names one of the planned files.

## Before 2026-06-24 — Memory becomes a real database

Items 27 and 28, the start of Phase 3. `memory.md` — one file, one user, the whole thing sent as
the system prompt every turn — was replaced by SQLite: `users`, `facts` and `messages`, every table
carrying `user_id` from day one even though Tabris had exactly one user at the time, because
multi-user readiness was a design constraint from the start rather than a migration to do later.
Distillation gained a hybrid trigger — after five exchanges or five minutes of inactivity,
whichever came first — replacing the CLI's own exit-based trigger, which had no equivalent in a
channel that never really "exits."
