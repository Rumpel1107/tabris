# Roadmap

> **What goes in this document:** what is pending. One line per item, in execution order — the `#` column is the running order, not a topic.
>
> Not here: why something was decided (`docs/decisions.md`), what already happened (`docs/log.md`), how the project is built (`CONTRIBUTING.md`). Portfolio-wide work — the pipeline, the publishable gate, what to write and publish about Tabris — is not Tabris's to hold: it lives in the workspace `PLAN.md`, same as the owner, the constraints and the gate already didn't.

Each item keeps its id in bold (`34b`, `35j`...) because it is already cited elsewhere in the repository — `docs/<id>/`, `CHANGELOG.md`, `docs/defects.md`, git commit messages — and those references would break if the id changed. The `#` column is the order this file reads in, not the id. What was tried, failed or measured on each item is in `docs/log.md`, dated.

## Where the project stands

Tabris stays in production, in daily use, and advances only in the waiting time of the portfolio's active projects (workspace `PLAN.md`, P8 and P16). **The order below was set on 2026-11-27 by the owner (D21), in three stages:** answers that can be trusted — memory and context — first, since their unreliability is what lowered its use; then a way to prove the tools in service work; then what makes Tabris **functional**. Before building a pending item, the solution other open-source assistants already have is looked for and copied — the code where its licence allows, the idea otherwise (D18).

**Functional** is stage 3 built whole, and its exit test is live: Tabris writes to the owner at an agreed hour without being asked, and each of its functions holds two weeks of use without his going to another assistant for it. Being reachable with his computer off holds since the move to the VPS. Reaching it does not freeze Tabris: the owner decides then whether it goes on (D21).

## Stage 1 — Answers that can be trusted

| # | Item | Status |
|---|---|---|
| 1 | **35g** — The distillation stops rewriting: it adds short facts and names the ones each replaces, never a merged wording — the main cause item 35t measured (`docs/35t/framing.md`, D19). Its probe compares two or three `memory` models on the new instruction, and what deserves to be a fact stays its question. Its Spec sets the size of active facts per turn past which search by meaning is taken up (D14's trigger), counted again once it is in service. Evidence added 2026-09-29, from the owner reading his 34 active rows: the distillation keeps circumstance whole (id 132 stored an entire solved troubleshooting session where the durable fact was one line of it; overnight a merge replaced it with id 134, longer still, keeping the whole diagnosis and adding the decision), and rows grow long and multi-subject, which is what a merge rewrites partially — DEF-15's mechanism. Rows also expire: ids 112 and 118 each hold something whose date has since passed; the owner proposed a periodic pass that clears what is transient or expired, which is in scope here and not in 35q, because a background pass that retires without asking is what lost the order in DEF-15 — it needs the owner's confirmation or a visible, reversible retire. Its first measurement is cheap and offline: replay stored conversations through two or three `memory` models under the same prompt and compare what each keeps. Since 2026-10-22 it also owns instructions about what the memory keeps, which item 35q leaves as facts (`docs/35q/plan.md` D25). Its Framing compares, with research, two shapes for a record that grows with every entry, such as a list of books read (invented): each entry a row of its own, never rewritten, in today's database, against a graph memory (Graphiti, Mem0) — the owner's call, 2026-10-23 | ✅ Goal closed 2026-12-13 (`docs/log.md`, its criteria in `docs/behaviour.md`); the offer that DEF-24 named was not reproduced, and the persona is unchanged. Next: the deploy security review, then the deploy, with the next tag |
| 2 | **35k** — A precise claim the turn never received: first slice is a probe measuring how often a stable fact is misremembered; also unifies the correction cycles now living side by side (D8 in `docs/35j/plan.md`) | ⬜ |
| 3 | **35l** — A fresh value can still be wrong: decide what makes a search result verified | ⬜ |
| 4 | **35o** — Act on the fact the user meant when they name a number: the model can read "el 3" as the third line rather than id 3, and the integer the tool receives looks valid either way; decide the control — confirm before retiring, or hand back the fact's content before acting | ⬜ |
| 5 | **35p** — Decide from the journal whether the `list_facts` path earns its place: a month of `facts: list_facts ran` against `facts: recited without the call` says how often the model uses the tool at all. Few or none, and the marker, the tool and the substitution come out, leaving the renderer and the persona line that actually fixed the recital; a usable fraction, and slices 3 and 4 are what raise it. The counting window opens the day the version carrying 35h is deployed, not the day it was built. Item 35q adds the instructions to the same count, from the day its slice 1 is deployed | ⬜ |

## Stage 2 — The tools in service proved to work

| # | Item | Status |
|---|---|---|
| 6 | **57** — A check that can be run again on every tool in service — transcription, images, memory, search — that says when one stops working. Takes in item 39b — measure the primary transcription's accuracy on real voice notes, which the owner reports as often wrong, then reassess Gemini 3.5 Transcribe as Groq's fallback — and the daily check that every configured model is still in its provider's catalog (D20). Prices and catalogs of every model are also reviewed monthly across the portfolio (workspace `STANDARDS.md`) | ⬜ |

## Stage 3 — Functional

| # | Item | Status |
|---|---|---|
| 7 | **38c** — Built by the method's sessions since 2026-11-28, for every product (the method's roadmap item 55, `method/docs/goals/vps-backup-pull.md`); Tabris's share is one line in its backup unit, deployed with its next tag. A daily copy of the database kept off the host the service runs on: found on 2026-11-11 that every copy lives on that one host, so losing it loses every user's memory. The portfolio asks for it of every product (workspace `STANDARDS.md`, P10). Ahead of the memory items by the owner's call | ⬜ |
| 8 | **34b** — Image input, slices 2-3: keep an image "in view" across the history window (the risky position bookkeeping), then say once it leaves. Marked for the freeze definition; closes DEF-7 | 🔶 slice 1 in service |
| 9 | **35s** — Share the primary search between users: each day, what is left of the month's quota divided by the days left and by the users who are active, the definition of active set in its Spec; past their share a user's searches go on through the fallback search, nothing refused, and the journal says so. Every search counts, an instruction's step, a briefing's or the model's own. Needed before item 39's briefing and before item 35q runs an instruction's steps (`docs/35q/spec.md` question 31) | ⬜ |
| 10 | **39** — Scheduled messages — Tabris speaking first: a cheap reminder and a costly recurring briefing, built as one Feature with the reminder shipped and verified first. A scheduled job is stored apart from the facts, so no merge can retire it (DEF-15); the daily report and the follow-up of a given product are recurring briefings. The briefing ships after item 35s, since it runs searches. Carries functional's exit test | ⬜ |
| 11 | **55** — MCP client: Tabris calls tools from existing MCP servers, the road for every integration (D18); a tool is allowed per user, the owner's only to start, and anything that writes asks the user before it runs. First server read-only. The same client later connects the portfolio's other products | ⬜ |
| 12 | **47a** — File tools: read and write inside a working directory, through an MCP server where one fits; prerequisite for 47b | ⬜ |
| 13 | **35q** — Standing instructions as their own kind of memory, carried out as far as code allows: kept apart from the facts so no merge can retire one (DEF-15), created, changed or removed only on the user's own agreement, and translated once into when it applies, the steps it requires and what the reply must contain; code decides when it applies and runs the steps that read on every turn — any trigger, not one kind — and the reply stays the model's. Widened on 2026-10-02 after a probe showed the planned block alone got the report's searches run 3 times in 20. Instructions on a schedule are item 39's. Trail in `docs/35q/` | 🔶 slice 1 in service (`v0.2.1`); Design closed 2026-10-24 (D27–D30); its first stretch decided 2026-11-13 — eleven slices, F1, F3, F4 and F5 (`docs/35q/plan.md` D31–D38); next, that stretch's Tasks, written when its turn comes |
| 14 | **35r** — The fact tools held back by code, not by their description: `remember_fact` and `update_profile` refused outside the turn's first round and on a message carrying an image or a document, each refusal a journal line — the fence item 35q's slice 3 builds for `save_instruction`, reused. Today only the tool's description asks the model to wait for the user. Needs 35q's slice 3 first, which is why it sits here and not in stage 1 (D21) | ⬜ |

## After functional

| # | Item | Status |
|---|---|---|
| 15 | **34d** — Telegram as a second channel: a thin adapter reusing item 34's core untouched (D5). Opens access to people for whom Discord's sign-up is the barrier. Weighed again when its turn comes: Tabris's destination channel is the portfolio's products, not a chat application (`docs/framing.md`) | ⬜ |
| 16 | **46** — Google Workspace (Calendar, Gmail, Drive) through MCP servers; OAuth by hand only where no server exists | ⬜ |
| 17 | **56** — Manage changes in the owner's repositories: branches, commits and pull requests following the `/method` flow, deploying only to a test environment of its own. Creating or deleting a repository and deploying to production stay the owner's; needs 55 and 47a, and the test environment is part of its Design | ⬜ |
| 18 | **47** — Notion through an MCP server | ⬜ |
| 19 | **34l** — Documents attached to a message: plain text first (no model change needed), then PDF, then office formats; reuses 34b's attachment handling | ⬜ |
| 20 | **35e** — A self-description that stays true as the code changes: derive the capabilities block from the tool definitions already sent on every call. Starts from the list of what Tabris can do that item 35q's first stretch builds, which then feeds the translation's prompt and the persona, each measured again (`docs/35q/plan.md` D37) | ⬜ |
| 21 | **38** — Basic ops: operator alerts on a private channel (aggregated, no message content), and narrowing broad `except Exception` blocks. The owner's shape for the channel (2026-09-30): an admin user defined in configuration receives them; item 35q's instruction-count warning is one of its first signals. The check of every model against its provider's live catalog, added here on 2026-10-15, is item 57's since D21. Indexes, structured logging and async I/O stay deferred until real concurrent load | 🔶 |
| 22 | **37a** — Recovery notice after an outage: tell each channel what was missed while the service was down | ⬜ |
| 23 | **39a** — Deliver a suspended person their export as a direct-message attachment; needs item 39's "check what is due" machinery | ⬜ |
| 24 | **54** — Tell active users when a new capability ships: one message per release that adds one. Needs item 39's speaking first; item 35q keeps no request for a planned capability (`docs/35q/spec.md` question 30), so this is the only notice | ⬜ |
| 25 | **38a** — Service control: a function-calling tool to start/stop a named service, closed allowlist only | ⬜ |

## Later (backlog, not ordered)

| Item | Status |
|---|---|
| **61** — A fresh turn forces a tool, not `web_search` itself: with a `fresh` verdict the first round requires some tool call, so a question about the conversation can reach `search_conversation` whatever the classifier says. Deterministic where item 35f's fix was a prompt change, measured by its probe (owner, 2026-12-02). Found in 35f's CLI check: "¿de qué hablamos ayer?" read `fresh` 3 of 3, and the forced web search led Tabris to retract a correct answer 2 of 3 (0 of 3 with the verdict pinned `stable`). Touches item 35j's correction cycle, so it is a slice of its own with its own measurement | ⬜ |
| **47b** — Terminal client, reusing the link-code identity; needs 47a | ⬜ |
| **48** — CLI UX remainder: `Ctrl+C` saves memory on exit, streaming responses | ⬜ |
| **49** — PM / Dev / Tutor role structure on top of the role→provider map | ⬜ |
| **50** — Specialized agents by strength (research, documents, images, video) as budget allows | ⬜ |
| **51** — Multi-provider parallel search aggregation; revisit only if single-provider quality proves insufficient | ⬜ |
| **52** — Add Brave as a second search provider, sequential fallback after Tavily | ⬜ |
| **53** — Spoken replies (text-to-speech) | ⬜ |
| **63** — Read OpenBot (`https://github.com/nightly-labs/openbot`) when the work reaches agents that persist: a TypeScript/Electron desktop app, created 2026-08, running persistent agents through local provider CLIs. It has solved three problems Tabris will meet — compacting each agent's conversation as it grows without losing what matters, a FIFO queue of messages per agent so none arriving mid-work is lost or served out of order, and agents that persist between conversations, each with its own workspace and history. Ideas only, never code: TypeScript, PolyForm Noncommercial since 0.1.12 (Apache-2.0 up to 0.1.11), and the portfolio copies only between its own products. Not followed: its agents act with full access and no per-action approval. The owner reviews it again then (owner, 2026-12-07) | ⬜ |
| **64** — An index at the head of every append-only file past about 50 entries — id, title, status — and the session ends with `tools/layout.py` silent on Tabris; `AGENTS.md` already carries no state. Moved from the method's roadmap item 24 (2026-12-12); described in the method's `references/project-layout.md` | ⬜ |
| **65** — The flow by Goal taken up: `docs/behaviour.md` started, and Tabris's own files' mentions of the phases that no longer exist rewritten. Moved from the method's roadmap item 40 (2026-12-12); described in the method's `docs/goal-flow/agreements.md` and `phases/goal.md` | ⬜ |