# Roadmap

> **What goes in this document:** what is pending. One line per item, in execution order — the `#` column is the running order, not a topic.
>
> Not here: why something was decided (`docs/decisions.md`), what already happened (`docs/log.md`), how the project is built (`CONTRIBUTING.md`). Portfolio-wide work — the pipeline, the publishable gate, what to write and publish about Tabris — is not Tabris's to hold: it lives in the workspace `PLAN.md`, same as the owner, the constraints and the gate already didn't.

Each item keeps its id in bold (`34b`, `35j`...) because it is already cited elsewhere in the repository — `docs/<id>/`, `CHANGELOG.md`, `docs/defects.md`, git commit messages — and those references would break if the id changed. The `#` column is the order this file reads in, not the id. What was tried, failed or measured on each item is in `docs/log.md`, dated.

## Where the project stands

Tabris stays in production, in daily use, and advances only in the waiting time of the portfolio's active projects (workspace `PLAN.md`, P8 and P16). The order runs in three stages (D21): answers that can be trusted first, then a way to prove the tools in service work, then what makes Tabris **functional**. Before an item is built, the solution other open-source assistants have is looked for and copied — the code where its licence allows, the idea otherwise (D18).

**Functional** is stage 3 built whole; its exit test is live: Tabris writes to the owner at an agreed hour without being asked, and each of its functions holds two weeks of use without his going to another assistant for it. The owner decides then whether it goes on (D21).

## Stage 1 — Answers that can be trusted

| # | Item | Status |
|---|---|---|
| 1 | **66** — Search by meaning over the user's facts: a turn carries only the facts relevant to the message, not all of them. Due because the facts block measured 27,165 characters a turn in service, past the 12,000 of D14's trigger (MEM-5, `docs/behaviour.md`); chosen ahead of 35k by the owner on 2026-12-14 (`docs/log.md`). Its page goes in `docs/goals/` | ⬜ next Goal, in hand. **Next session:** `slice-designer`, in the call apart, proposes its page, cut and the owner's questions (reuse first; candidates: keyword search as the deterministic first step, embeddings through the existing providers, a local model — each checked online and by probe); then the questions in one message, the estimate and the yes |
| 2 | **35g** — The rest of the Goal's live check after `v0.2.9`: a fact said appears once a distillation has run; fact 182, superseded by 183, retired by hand if the distillation leaves it | ⬜ |
| 3 | **68** — Fix: what a test needs before its subject is made in one place per kind — `create_user(` is called by hand 133 times across 17 test files; one helper in `tests/conftest.py` (the method's commit `7b49c84`) | ⬜ |
| 4 | **35k** — A precise claim the turn never received: a probe of how often a stable fact is misremembered, and one correction cycle instead of those living side by side (D8 in `docs/35j/plan.md`) | ⬜ |
| 5 | **35l** — A fresh value can still be wrong: decide what makes a search result verified | ⬜ |
| 6 | **35o** — When the user names a fact by number, act on the fact meant, not the line read as that number: confirm before retiring, or hand back the fact's content first | ⬜ |
| 7 | **35p** — Decide from a month of journal, counted from the deploy carrying 35h, whether the `list_facts` path earns its place: few calls and it comes out, a usable fraction and item 35h's slice 4 raises it | ⬜ |

## Stage 2 — The tools in service proved to work

| # | Item | Status |
|---|---|---|
| 8 | **57** — A check run again on every tool in service — transcription, images, memory, search — that says when one stops working; takes in item 39b's transcription accuracy and the daily catalog check of every model (D20) | ⬜ |

## Stage 3 — Functional

| # | Item | Status |
|---|---|---|
| 9 | **38c** — A daily copy of the database kept off its host, since every copy lives on the host it protects (workspace P10); built by the method for every product, Tabris's share one line in its backup unit, deployed with its next tag | ⬜ |
| 10 | **67** — The deploy takes the method's shape: built and tested on the homelab, the server installing only a signed bundle, no build or test tools in production (the method's `references/deploy.md`, commits `076958e`, `b1d5abf`); waits on a method session adapting its scripts to a Python service, and on the owner's decisions on the signing key and server access | ⬜ |
| 11 | **34b** — Image input, slices 2-3: the user's image stays "in view" across the history window, and Tabris says once it leaves; closes DEF-7 | 🔶 slice 1 in service |
| 12 | **35s** — Share the primary search between active users by what is left of the month's quota, past their share through the fallback search, nothing refused; needed before item 39's briefing and 35q's steps | ⬜ |
| 13 | **39** — Scheduled messages, Tabris speaking first: a reminder shipped first, then a recurring briefing after 35s, stored apart from the facts (DEF-15); carries functional's exit test | ⬜ |
| 14 | **55** — MCP client: Tabris calls tools of existing MCP servers, allowed per user and the owner's alone at first, the first server read-only, asking before anything that writes; the road for every integration and for the portfolio's products (D18) | ⬜ |
| 15 | **47a** — File tools: read and write inside a working directory, through an MCP server where one fits; prerequisite for 47b | ⬜ |
| 16 | **35q** — Standing instructions as their own kind of memory, apart from the facts, changed only on the user's agreement, carried out by code as far as it allows; trail in `docs/35q/` | 🔶 slice 1 in service (`v0.2.1`); first stretch decided (`docs/35q/plan.md` D31–D38) |
| 17 | **35r** — `remember_fact` and `update_profile` held back by code, not their description, reusing 35q's slice 3 fence (D15) | ⬜ |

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
| **65** — The flow by Goal taken up: `docs/behaviour.md` started, and Tabris's files' mentions of the retired phases rewritten (the method's `phases/goal.md`) | ⬜ |