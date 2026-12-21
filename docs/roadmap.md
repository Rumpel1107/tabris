# Roadmap

> **What goes in this document:** what is pending. One line per item, in execution order — the `#` column is the running order, not a topic.
>
> Not here: why something was decided (`docs/decisions.md`), what already happened (`docs/log.md`), how the project is built (`CONTRIBUTING.md`). Portfolio-wide work — the pipeline, the publishable gate, what to write and publish about Tabris — is not Tabris's to hold: it lives in the workspace `PLAN.md`, same as the owner, the constraints and the gate already didn't.

Each item keeps its id in bold (`34b`, `35j`...) because it is already cited elsewhere in the repository — `docs/<id>/`, `CHANGELOG.md`, `docs/defects.md`, git commit messages — and those references would break if the id changed. The `#` column is the order this file reads in, not the id. What was tried, failed or measured on each item is in `docs/log.md`, dated.

## Where the project stands

Tabris stays in production, in daily use, and advances only in the waiting time of the portfolio's active projects (workspace `PLAN.md`, P8 and P16). Since D27 what makes Tabris **functional** leads, in the owner's order, and each of its Goals is followed by one item that makes answers trustworthy or proves the tools in service work — the stage column says which. Before an item is built, the solution other open-source assistants have is looked for and copied — the code where its licence allows, the idea otherwise (D18).

**Functional** is every row of stage 3 built; its exit test is live: Tabris writes to the owner at an agreed hour without being asked, and each of its functions holds two weeks of use without his going to another assistant for it. The owner decides then whether it goes on (D21).

## In order

| # | Stage | Item | Status |
|---|---|---|---|
| 0 | 3 | **74** — Claude as a provider: `general` calls Anthropic's API directly, on the owner's credits, to compare it with DeepSeek for a few days; Haiku 5.5 and Sonnet 5.5 probed first (owner, 2026-12-20: cap 0.60 USD, the probe 2 on Anthropic credits). Item 71's Goal paused for it. Its page: `docs/goals/claude-provider.md` | 🔶 every slice built, Sonnet 5.5 at effort `medium` first in `general`; reviews, `v0.4.1` and the live check next (2026-12-20) |
| 0b | 1 | **75** — From real use (2026-12-18 to 12-21): a user asked for a composed message on three weekdays at a set hour. Diagnosed from the journal and the user's own export (read, then deleted): (a) no task was ever stored — Tabris answered with the content, saved the wish as a fact, and later told the user it would send nothing «outside the agreed send hours», promising what it cannot do: a reminder sends fixed text, and composing at the hour is item 39 continued, not built; (b) on the day, the fact naming the hour and about a dozen preferences on that topic were not carried — with more facts than `FACTS_TURN_MAX_CHARS`, a turn carries 5 recent and 10 by meaning, 2,866 characters of 8,000 used, while the topic holds about 17 active facts; the reply broke four stated preferences. Not the load, not a provider error; Sonnet 5.5 entered `general` the day before, unmeasured as a cause. Owner's decisions (2026-12-21), both joining `v0.4.2`, each probed before it changes: (1) option A — asked for a composed message at an hour, Tabris says it cannot yet and offers a fixed reminder to ask for it (the reminder tool's description, `docs/operations.md` § Changing the reminder tool's description), about 0.05 USD; (2) option A — a turn carries facts by meaning until `FACTS_TURN_MAX_CHARS` is filled, not a fixed 10, about 1,300 more input tokens a turn, 0.05–0.10 USD to build. Then item 39 continued as the next Goal: the owner asks to review the roadmap's order and how fast it can come — what was built is «great but not practical enough» (owner, 2026-12-21); its dependency on 35s is weighed then, a composed routine needing no search. No deploy, `v0.4.2` included, until it is solved (owner, 2026-12-21) | 🔶 diagnosed, decided (2026-12-21) |
| 1 | 3 | **71** — Interval reminders: one task repeats every N minutes inside a daily window, on chosen weekdays, until a date or for a number of days, its times computed by code; one slot, one confirmation, cancelled at once. Found in item 39's live use, when a request for every 45 minutes made 16 tasks, 16 confirmations, and an hour and an end date the model invented (owner, 2026-12-16: option A, its own Goal, cap 0.30 USD, raised to 0.45 at the reviews). Carries functional's exit test with item 39's reminders (TASK-1 to TASK-19). Its page: `docs/goals/interval-reminders.md` | 🔶 built and reviewed, cap raised to 0.45; `v0.4.0` in service since 2026-12-16 20:41 UTC (journal); live use next (2026-12-20) |
| 1b | 1 | **72** — Fix, reminders left as is at item 39's close: a recurring task asked again after N sends gets a confirmation whose last day is N sends past the real end (`_last_for_times` ignores `occurrences`); a text that always fails on the command line keeps its claim and is retried every 5 minutes, uncounted; a reminder sent whose record keeps failing is sent again every 5 minutes while the database refuses writes. From item 71's reviews: an interval duplicate asked on a later day confirms from that day, not the series' first; one asked while Tabris is down names a past next time; a window wholly inside the spring-forward gap on its last day names a last day with no send. One Goal with item 73 (owner, 2026-12-20), its page `docs/goals/reminder-fixes.md` | 🔶 every slice built, the probe 42/42 on both models; review fixes, `v0.4.2` and live checks next (2026-12-20) |
| 1c | 1 | **73** — To review after item 71's live checks: an interval reminder down to every minute, not 15 (owner, 2026-12-16: short runs need it, long ones are unlikely). The 15 was the agent's call, unmeasured (`MIN_INTERVAL_MINUTES`, `core/schedule.py`). Below 5 a series meets the 5-minute stale claim and late text (`CLAIM_STALE_MINUTES`, `LATE_AFTER_MINUTES`): a retried or late send can land on the series' next one, so those two are separated first; and a misread «cada minuto» sends about 660 messages a day — whether a cap on sends per day or on the run's length replaces the 15 is decided then. Delivery checks every 30 s (`DELIVERY_PASS_SECONDS`), enough for one a minute. Changing the minimum also changes `tools/probe_schedule.py`'s 10-minute case, which judges the reply by the text of `MIN_INTERVAL_MINUTES` (item 74's review). In item 72's Goal: at most 60 sends a day per series, one minute allowed (owner, 2026-12-20) | 🔶 with item 72 (2026-12-20) |
| 2 | 1 | **35g** — The rest of the Goal's live check after `v0.2.9`: a distillation ran on 2026-12-14 and left fact 182 active beside 183 (owner's query, 2026-12-15); the owner retires it from Discord, after its list, and checks the new fact in it | ⬜ |
| 3 | 3 | **55** — MCP client: Tabris calls tools of existing MCP servers, allowed per user and the owner's alone at first, the first server read-only, asking before anything that writes; the road for every integration and for the portfolio's products (D18) | ⬜ |
| 4 | 1 | **68** — Fix: what a test needs before its subject is made in one place per kind — `create_user(` is called by hand 133 times across 17 test files; one helper in `tests/conftest.py` (the method's commit `7b49c84`) | ⬜ |
| 5 | 3 | **35s** — Share the primary search between active users by what is left of the month's quota, past their share through the fallback search, nothing refused; needed before row 7 and 35q's steps | ⬜ |
| 6 | 1 | **35k** — A precise claim the turn never received: a probe of how often a stable fact is misremembered, and one correction cycle instead of those living side by side (D8 in `docs/35j/plan.md`) | ⬜ |
| 7 | 3 | **39** (continued) — Scheduled tasks that run a Tabris turn at their hour — a daily report, the best prices of a product — on item 39's table (TASK-1 to TASK-19); needs 35s, since each run spends the shared search quota. Running cost to state in its estimate: about 0.002–0.005 USD a run (owner, 2026-12-15) | ⬜ |
| 8 | 3 | **47a** — File tools: read and write inside a working directory, through an MCP server where one fits; prerequisite for 47b | ⬜ |
| 9 | 1 | **35l** — A fresh value can still be wrong: decide what makes a search result verified | ⬜ |
| 10 | 3 | **67** — The deploy takes the method's shape: built and tested on the homelab, the server installing only a signed bundle, no build or test tools in production (the method's `references/deploy.md`, commits `076958e`, `b1d5abf`); waits on a method session adapting its scripts to a Python service, and on the owner's decisions on the signing key and server access — passed over while it waits | ⬜ |
| 11 | 1 | **35o** — When the user names a fact by number, act on the fact meant, not the line read as that number: confirm before retiring, or hand back the fact's content first | ⬜ |
| 12 | 3 | **35q** — Standing instructions as their own kind of memory, apart from the facts, changed only on the user's agreement, carried out by code as far as it allows; trail in `docs/35q/` | 🔶 slice 1 in service (`v0.2.1`); first stretch decided (`docs/35q/plan.md` D31–D38) |
| 13 | 1 | **35p** — Decide from a month of journal, counted from the deploy carrying 35h, whether the `list_facts` path earns its place: few calls and it comes out, a usable fraction and item 35h's slice 4 raises it | ⬜ |
| 14 | 3 | **34b** — Image input, slices 2-3: the user's image stays "in view" across the history window, and Tabris says once it leaves; closes DEF-7 | 🔶 slice 1 in service |
| 15 | 2 | **57** — A check run again on every tool in service — transcription, images, memory, search — that says when one stops working; takes in item 39b's transcription accuracy and the daily catalog check of every model (D20) | ⬜ |
| 16 | 3 | **38c** — A daily copy of the database kept off its host, since every copy lives on the host it protects (workspace P10); built by the method for every product, Tabris's share one line in its backup unit, deployed with its next tag | ⬜ |
| 17 | 3 | **35r** — `remember_fact` and `update_profile` held back by code, not their description, reusing 35q's slice 3 fence (D15) | ⬜ |

## After functional

| # | Item | Status |
|---|---|---|
| 18 | **34d** — Telegram as a second channel, for people whom Discord's sign-up stops; weighed again then, the destination channel being the portfolio's products (`docs/framing.md`) | ⬜ |
| 19 | **46** — Google Workspace (Calendar, Gmail, Drive) through MCP servers; OAuth by hand only where no server exists | ⬜ |
| 20 | **56** — Manage changes in the owner's repositories through the `/method` flow, deploying only to a test environment of its own; creating or deleting a repository and deploying to production stay the owner's; needs 55 and 47a | ⬜ |
| 21 | **47** — Notion through an MCP server | ⬜ |
| 22 | **34l** — Documents attached to a message: plain text first, then PDF, then office formats; reuses 34b's attachment handling | ⬜ |
| 23 | **35e** — A self-description that stays true as the code changes, derived from the tool definitions sent on every call (`docs/35q/plan.md` D37) | ⬜ |
| 24 | **38** — Basic ops: aggregated alerts with no message content to an admin user set in configuration, and narrower `except Exception` blocks | 🔶 |
| 25 | **37a** — Recovery notice after an outage: tell each channel what was missed while the service was down | ⬜ |
| 26 | **39a** — Deliver a suspended person their export as a direct-message attachment; needs item 39 | ⬜ |
| 27 | **54** — Tell active users when a release adds a capability, the only notice of one (`docs/35q/spec.md` question 30); needs item 39 | ⬜ |
| 28 | **38a** — Service control: a tool to start or stop a named service, closed allowlist only | ⬜ |
| 29 | **70** — Answer the visitors of the maintainer's portfolio site (workspace P22) as a public-visitor user: questions about what is already public of his projects, by retrieval over those texts only, and messages for him passed on; starts once Tabris is functional (D21), a visitor role reads only public material, may leave a message, never writes memory or uses other tools and every visitor's text is untrusted, and the channel has a spending cap of its own inside workspace P14; needs a web channel and retrieval over documents. Risks: prompt injection, open-ended cost, invented claims before recruiters (owner, 2026-12-15) | ⬜ |

## Later (backlog, not ordered)

| Item | Status |
|---|---|
| **61** — A `fresh` turn forces some tool call, not `web_search` itself, so a question about the conversation reaches `search_conversation` (`docs/log.md`, 2026-12-02); a slice with its own measurement | ⬜ |
| **47b** — Terminal client, reusing the link-code identity; needs 47a | ⬜ |
| **48** — CLI UX remainder: `Ctrl+C` saves memory on exit, streaming responses | ⬜ |
| **49** — PM / Dev / Tutor role structure on top of the role→provider map | ⬜ |
| **50** — Specialized agents by strength (research, documents, images, video) as budget allows | ⬜ |
| **51** — Multi-provider parallel search aggregation; revisit only if single-provider quality proves insufficient | ⬜ |
| **52** — Add Brave as a second search provider, sequential fallback after Tavily | ⬜ |
| **53** — Spoken replies (text-to-speech) | ⬜ |
| **63** — When the work reaches agents that persist, read how OpenBot (`https://github.com/nightly-labs/openbot`) compacts a growing conversation, queues each agent's messages in order and keeps agents between conversations; ideas only (PolyForm Noncommercial), not its full access without approval | ⬜ |
| **64** — An index at the head of every append-only file past about 50 entries, and `tools/layout.py` silent on Tabris (the method's `references/project-layout.md`) | ⬜ |
| **69** — A vector batch refused for one fact's content stalls its whole window of 100 every turn: split a refused batch so the other facts get their vectors (item 66's review, 2026-12-14) | ⬜ |
| **65** — The flow by Goal taken up: `docs/behaviour.md` started, and Tabris's files' mentions of the retired phases rewritten (the method's `phases/goal.md`) | ⬜ |