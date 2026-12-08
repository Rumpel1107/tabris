# Framing — The distillation stops rewriting (item 35g)

An Exploration: it ends in the decision below, and no code was written.

## Research

How others keep a fact that changes, read on 2026-12-05; the six assistants read for item 35t are in `docs/35t/framing.md`.

- In Tabris, a retired fact stays in the database (`is_active = 0`); what is lost is what the model sees, since `analyze_memory` asks for one merged wording that retires the facts it overlaps — `core/memory_manager.py`.
- Mem0 only adds since v2.0.0 (2026-04): a new memory names the ones it supersedes, and contradictions pile up — https://pypi.org/project/mem0ai/2.0.0/
- Graphiti invalidates a fact with a date and the episode that did it, instead of overwriting it; it needs a graph database — https://help.getzep.com/facts
- Letta edits memory by exact span and keeps full rewrites for a background agent — https://docs.letta.com/guides/agents/base-tools
- **Assumption (unverified):** a graph memory decides what contradicts what with a model call too, so it can miss a contradiction as the distillation can.

## Problem

Someone who uses Tabris daily finds a fact recalled changed, mixed with another, or gone, because after each exchange the distillation rewrites overlapping facts into one longer wording and a part is lost in the rewrite. They correct it, repeat what they already said, and stop trusting what Tabris states about them.

## Who it is for

Every user whose facts grow past a handful; today, the owner.

## Evidence it matters

- Production, 2026-11-11 (`docs/35t/framing.md`): of the busiest user's 162 facts, 114 retired, 105 of them replaced by another, 100 within a week; an active fact averages 456 characters, and one was rewritten 18 times.
- The owner reading his 34 active rows, 2026-09-29: whole troubleshooting sessions kept where the durable fact was one line, rows long and multi-subject, and rows whose date has passed (ids 112 and 118). DEF-15 is the same mechanism.

## Out of scope

- A graph memory, for now. The owner's intuition is that one would help (2026-12-06); it stays under D14's trigger for M3, and the probe below counts the cases a relation between facts would have answered, so the next decision on it has evidence.
- Search by meaning over the facts: the size of active facts a turn past which it is taken up is set in the Spec, and counted again once the distillation stops rewriting (D14).
- Changing the `memory` model outside the probe.

## Decision

**C — A now, in today's database, the graph kept under D14** (owner, 2026-12-06; D24):

1. The distillation adds short facts, one subject each, and never writes a merged wording.
2. A fact is retired only when a new one contradicts it; the retired fact keeps a link to the one that replaced it, the date and the message that did it — Graphiti's idea without its database.
3. A record that grows with every entry, such as a list of books read (invented), is one row an entry, never rewritten.
4. Facts whose date has passed are proposed for retirement, with the owner's confirmation or a visible, reversible retire — never a silent background pass (DEF-15). The Goal chose confirmation (`docs/goals/short-facts.md`, question 1).
5. Its probe replays stored conversations through two or three `memory` models on the new instruction, offline, and counts what each keeps, what it retires wrongly, and the cases that needed a relation between facts. What deserves to be a fact stays its question.

Next: item 35g as a Feature, its Goal's page.

---

**Exit gate**

- [x] Research done and sources cited
- [x] Problem is one paragraph a stranger could read
- [x] Anti-scope is named
- [x] Evidence exists beyond the owner's intuition
- [x] No `[NEEDS CLARIFICATION]` marker is left unresolved
- [x] Every claim here was confirmed in conversation before it was written down
