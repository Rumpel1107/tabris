# Framing — Why Tabris forgets what was talked about (item 35t)

An Exploration: it ends in the decision below, and no code was written.

## Research

How six open-source assistants and memory layers keep what a user said, read on 2026-11-11.

- Hermes Agent (MIT) keeps every transcript in SQLite with a full-text index and gives the model a keyword search over it, with no model call; pruning is off by default. Its memory is edited by `add`, `patch` — one span inside an entry — and `remove`; there is no whole-entry rewrite — https://hermes-agent.nousresearch.com/docs/user-guide/features/memory, https://hermes-agent.nousresearch.com/docs/user-guide/sessions
- nanobot (MIT) appends dated summaries to a log that is never rewritten, and a scheduled pass makes the smallest targeted edit to the curated memory; every change is recorded and can be undone — https://raw.githubusercontent.com/HKUDS/nanobot/main/docs/memory.md
- OpenClaw (MIT) keeps one dated note per day, append-only, apart from a curated memory file; its search needs embeddings — https://docs.openclaw.ai/concepts/memory
- Mem0 (Apache-2.0) had the design Tabris has — a model call after the exchange choosing to add, rewrite or delete each memory — and removed the rewrite and the delete in v2.0.0 (2026-04-14): memories accumulate, and a new one names the ones it supersedes. No reason is stated — https://docs.mem0.ai/changelog/sdk, https://raw.githubusercontent.com/mem0ai/mem0/main/mem0/configs/prompts.py
- Graphiti (Apache-2.0) invalidates an old fact with a date instead of overwriting it, and keeps the source exchange as provenance; it needs a graph database — https://raw.githubusercontent.com/getzep/graphiti/main/graphiti_core/edges.py
- Letta (Apache-2.0) stores every message and keeps it retrievable after compaction; memory is written by the model's own tool calls during the turn — https://docs.letta.com/guides/agents/memory, https://docs.letta.com/guides/agents/archival-memory
- In Tabris, the distillation's instruction asks for what the measurement below shows: a new fact that overlaps a known one is written as a single merged wording that retires the others, and an event that happened once is not recorded — `core/memory_manager.py`, `analyze_memory`.
- In Tabris, the history sent to the model is the newest 60 messages cut at 40,000 characters, and a message is erased for good after 30 days — `config.py`, `MAX_HISTORY`, `HISTORY_MAX_CHARS`, `MESSAGE_RETENTION_DAYS`.
- **Assumption (unverified):** the published criticism of Mem0's earlier rewrite step — silent wrong deletions — comes from third-party posts, not from Mem0.

## Problem

Someone who uses Tabris daily tells it things it later does not know. In the owner's order of frequency: something it knew for weeks stops being known; what was agreed one day is not recalled on a later one; a fact is recalled changed or mixed with another. Each time, the user notices, corrects it and repeats what was already said, and stops trusting what Tabris states about them. A record that grows with every entry — when the last training session was (invented) — is the sharpest case: it is asked for often and kept nowhere.

## Who it is for

Every user whose use spans more than a few days, which today is the owner. A user with a handful of facts and few messages does not meet the problem yet: the second user's six facts were never rewritten.

## Evidence it matters

Counted on production's database on 2026-11-11 with `docs/35t/measure.sql` and `docs/35t/measure-window.sql`, which select no content. The busiest user:

| Measured | Result |
|---|---|
| Facts created since 2026-08-22 | 162: 48 active, 114 retired |
| Retired because another fact replaced it | 105 of 114 |
| How long a retired fact lived | 67 under a day, 100 under a week, 1 over a month |
| A replacement against what it replaced | longer in 101 of 136 pairs; 718 to 812 characters on average |
| Rewrites behind an active fact | none behind 23, at least one behind 31, five or more behind 13, 18 behind one |
| An active fact's length | 456 characters on average, 2,259 the longest |
| Active facts sent on every turn | 23,923 characters |
| The history window | 38 of the 60 messages its count allows, three days of use; one reply of 23,985 characters takes 60% of the size bound |
| Rows in `instructions` | none: a standing instruction lives as a fact |

The three candidate causes, against those counts:

- **The distillation rewriting or retiring facts — the main cause.** Facts are paragraphs written again on most passes, which is what the instruction asks for.
- **The history window — minor.** The previous day of use is inside it. One oversized reply can push the rest out.
- **No way to reach older conversation — real, unmeasured.** What is older than the window exists for Tabris only if the distillation kept it. No dated case was available to count against.

The measurement pairs a retired fact with one created within 10 seconds of it, since no row names what replaced it; where one pass created two facts a chain is overstated. The share retired and the lifetimes do not depend on the pairing.

Not measured: whether Tabris misses something that is inside the window. That would be the answering model, and only a case can show it.

## Out of scope

- Forgetting inside one conversation: rare, and not a problem to the owner today.
- The daily report, a search carried out on a standing instruction, and reminders: diagnosed before this (DEF-15, and item 35q's probe of 2026-10-02), and owned by items 39 and 35q.
- Changing the model that answers or distils before the distillation's instruction changes: it would measure which model merges paragraphs best, a task the decision removes. The comparison runs inside item 35g's probe.
- Keeping conversation past 30 days: it changes one of the two privacy deletions the constitution names (principle 9), and is decided in item 35f's Framing.
- A graph database (D14).
- Search by meaning over the facts, for now: the 23,923 characters sent on every turn come from 48 facts written as paragraphs, so the volume is counted again once the distillation stops rewriting. If a user's active facts still pass the size item 35g's Spec sets, D14's trigger for it holds. Over stored conversation it is weighed in item 35f's Framing.

## Decision

**Build, in this order** (owner, 2026-11-11; D19):

1. **Item 35u** — one message cannot take more than a share of the history window.
2. **Item 35v** — a dated record of events that is only ever added to, with a tool to write to it and one to read it.
3. **Item 35g** — the distillation stops rewriting: it adds short facts and names the ones each replaces. Its probe compares two or three `memory` models on the new instruction.
4. **Item 35f** — search over stored conversation, moved from second to fourth: the cause with least support in the counts.

Items 35u and 35v come first because they are short and need no change to a model's instruction, while item 35g's probe is prepared; the cost is that the main cause stays in service meanwhile. Scheduled messages (item 39) stay after the memory items: item 35g stops a merge from rewriting the report, and running it on time remains item 39's.

---

**Exit gate**

- [x] Research done and sources cited
- [x] Problem is one paragraph a stranger could read
- [x] Anti-scope is named
- [x] Evidence exists beyond the owner's intuition
- [x] No `[NEEDS CLARIFICATION]` marker is left unresolved
- [x] Every claim here was confirmed in conversation before it was written down
