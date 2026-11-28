# Framing — Tabris

> **What goes in this file:** what Tabris is and is not, for whom, and why it is worth building — today and as a destination.
> **What stays out:** how it is built (`CONTRIBUTING.md`); what is pending, the definition of functional and its exit test (`docs/roadmap.md`); what was decided after it (`docs/decisions.md`); the principles it does not negotiate (`memory/constitution.md`).
>
> Owner: Rumpel · Last updated: 2026-11-27 · Shared out of the former `PLAN.md` in an interview with the owner on 2026-11-17 and 2026-11-27.

## Research

- Tabris predates the method, so no Phase 1 research was done before it was built; it has been in production since its move to the VPS — `docs/log.md`.
- Before a pending item is built, the solution other open-source assistants already have is looked for and copied — `docs/decisions.md`, D18.

## Problem

Tabris is used less than it was, because its answers cannot be trusted: its memory fails, its transcription of voice notes is often wrong, and recent photos were not analysed (owner, 2026-11-27). Today it is a chat with a memory, not yet the assistant it was designed as.

## What Tabris is

**Today:** a personal assistant, always available. What sets it apart is a persistent personal memory; that it is multichannel — a person talks to it through whichever channel they use and is not tied to one tool; that it is multimodal — text, voice, images, links; and that it identifies the person's patterns. Discord is its channel because it was the simplest way to start, never its goal.

**Destination:**
1. **Reached from inside the portfolio's products** — a person using one of them talks to Tabris there. Its answers rest on what the products hold of that person, for a complete picture; with no product, on what its conversations hold. Needs the central account (workspace `PLAN.md`, P6).
2. **The owner's channel for managing his development projects**, a harness of the kind of Claude Code or Codex. Last in priority.

## Who it is for

In this order: the owner's own instance; the people who use the portfolio's products, who reach Tabris through them — access is limited today because the products' is; and anyone who clones the repository and runs their own, a property kept but not actively maintained, since the integrations with the products exist only in the owner's instance.

## Evidence it matters

The owner and invited testers use it daily, and its use fell when its answers stopped being reliable (owner, 2026-11-27). The pains found in use set the roadmap's order (D18).

## Out of scope

- **Acting on its own without confirmation:** everything it writes outside its own memory is asked first.
- **Sharing anything between users:** each person's memory is theirs alone, in the same instance.
- **Replacing the products' screens:** it can be a way in — writing a record into a product's database — and a way out — an analysis or a summary of what a product holds — but the record lives in the product, and the product's screen stays the main way to use it.
- **Parity with Claude, ChatGPT or Gemini, for now:** its value is answers based on what it knows of the person.

## Decision

Build, in the waiting time of the portfolio's active projects (workspace `PLAN.md`, P16), until its value becomes a priority in the products.
