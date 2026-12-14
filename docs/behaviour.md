# Behaviour

> **What goes in here:** what Tabris does today, in the user's words: a section an area, each holding the stories and numbered criteria of the Goals closed there; a changed behaviour's criteria replaced, never added beside.
> **What stays out:** how it is built, in `CONTRIBUTING.md`; what is pending, in `docs/roadmap.md`; why, in `docs/decisions.md`; a Goal still being built, on its page in `docs/goals/`.

## Memory

### Short facts (35g, D24)

As a daily Tabris user, I want what I tell it kept as short, separate facts, an old fact replaced only when I contradict it, so that what it knows about me stays correct and whole.

- **MEM-1** — Given the facts "lives in Lisbon" / "vive en Lisboa" and "drinks coffee without sugar" / "toma café sin azúcar" (invented), when the user says "I moved to Porto" / "me mudé a Porto", then "lives in Lisbon" is retired (`retired_at`, the retirement's date) with a link to the new fact "lives in Porto" and the id of the message that said it; the coffee fact stays active with the same wording.
- **MEM-2** — Given any facts, when the user says something that contradicts none of them — "I started reading Dune" / "empecé a leer Dune" (invented) — then one short fact is added, and no fact is retired or rewritten.
- **MEM-3** — Given the user says "I finished Dune" / "terminé Dune" and days later "I finished Foundation" / "terminé Fundación" (invented), then two facts are active and neither replaces the other: a finished entry of a record (books, trips) is a fact, and so is a decision that closes a problem, kept to one line — after a long troubleshooting talk, "uses a wired connection for the console" / "usa conexión por cable para la consola" (invented) and not the diagnosis; a passing state — "is fixing the router right now" / "está arreglando el router ahora" (invented) — is not. The instruction holds neither "never split one fact" nor "an event is not a fact".
- **MEM-4** — Given an active multi-subject fact "lives in Lisbon, drinks coffee without sugar" (invented), when the user says "I moved to Porto", then the fact is retired and its parts not contradicted — the coffee — are written again as short facts in the same distillation.
- **MEM-5** — Given a turn that carries facts, then the journal records the user's id, how many facts were carried of how many are active, and the size of the block carried (`render_facts` of the selection, not `list_facts`' rendering), never content; when every active fact rendered passes 12,000 characters, the line names that whole size and says so (amended by item 66).
- **MEM-6** — Given a message id the distillation names that is not among the turns it was shown, or a fact id it cites that was not among the facts shown, then that id is dropped and never stored, and the journal records how many were dropped, never content. A dropped message id leaves the retirement with its date and no message id; it never falls back to the batch's last message.
- **MEM-7** — Given the distillation's batch, then each user turn reaches the model with its id and its local time stamp, and the instruction carries today's date in the user's zone, so "next Tuesday" can be written as a date and a turn can be named.

### Facts by relevance (66, D26)

As a daily Tabris user with hundreds of facts stored, I want each turn to carry only the facts that bear on what I just said, so that the answer uses what it knows about me without dragging the whole list into every call.

- **MEM-8** — Given a user's active facts, among 200 unrelated invented ones, include "is vegetarian" / "es vegetariano", when the user asks "what could I cook tonight?" / "¿qué cocino esta noche?", then the system prompt carries "is vegetarian", and the facts it carries are at most `FACTS_TURN_MAX_CHARS` characters.
- **MEM-9** — Given the fact "has a dog named Toby" / "tiene un perro llamado Toby" (invented) among 200 others, when the user writes "Toby is sick" / "Toby está enfermo" and the meaning search is unavailable, then that fact is carried: a word of the message found in a fact selects it.
- **MEM-10** — Given facts saved in the last turns, then the `FACTS_TURN_RECENT` most recently created active facts are always carried, whatever the message says.
- **MEM-11** — Given a user whose whole facts block fits in `FACTS_TURN_MAX_CHARS`, then every active fact is carried, in today's order, and no outside call is made to choose them.
- **MEM-12** — Given a user with more facts than the turn carries, when they ask "what do you remember about me?" / "¿qué recuerdas de mí?", then `list_facts` places every active fact and instruction, not the turn's selection.
- **MEM-13** — Given the user asks to forget a fact the turn did not carry, then `forget_fact` acts only on a fact this turn carried or a `list_facts` answer in the history showed, and refuses any other id with the "No active fact" result and a journal line; the model reaches every fact through `list_facts`.
- **MEM-14** — Given the meaning search refuses, stays silent or passes its wait, or an active fact lacks a usable vector of the configured model (kind `incomplete`), then the turn is answered with the facts chosen by words and recency within its bound, and the journal records the fallback's kind, never content.
- **MEM-15** — Given users A and B both have facts, then A's turn never selects, nor compares against, B's facts or B's stored vectors; erasing A's account erases A's vectors with A's facts.
- **MEM-16** — Given a fact just saved, then its vector is written without the user waiting for it, in batches until none is missing, at most `EMBED_FILL_BATCHES` a turn; until it exists the fact is reachable by recency.
- **MEM-17** — Given a retired fact (`is_active = 0`), then it is never carried, its vector notwithstanding.

## Conversation search

### Searching earlier conversations (35f, D18)

As a Tabris user, I want it to search our earlier conversations, by topic or by date, so that it can answer me about something we discussed even when it is no longer in its context.

- **SRCH-1** — Given users A and B both have a stored message containing a word, when A's turn searches that word, then only A's messages come back.
- **SRCH-2** — Given A has an undone message (`is_active = 0`) that matches, when A searches, then it is not returned.
- **SRCH-3** — Given a stored message "La receta lleva 500 g de harina" / "The recipe takes 500 g of flour" (invented), when the search is "HARINA" / "flour", then it is found. The query is split into words on spaces and punctuation; case and accents are removed from both sides; a message matches when every word appears in it as a substring ("cafe" finds "café" and "cafetería"). A message with no text is never a match.
- **SRCH-4** — Given the user's timezone is America/Lima (UTC−5, invented) and a message stored at 2026-12-02 03:00 UTC, when the search asks for 2026-12-01, then it is found, stamped with its local time in `stamp_time`'s format.
- **SRCH-5** — Given messages across several days, when the search asks from 2026-11-24 to 2026-11-28, then only messages inside those local days come back, both ends included; a range whose start is after its end, or a date that does not parse as `YYYY-MM-DD` ("ayer", "12/01/2026"), is refused with a reason the model can read, and nothing is searched.
- **SRCH-6** — Given a search with neither words nor dates — a query that yields no word once split and stripped of accents ("¿?", "!!!") counting as no words — then it is refused with a reason the model can read.
- **SRCH-7** — Given words and dates in one search, then each narrows the other.
- **SRCH-8** — Given a stored reply of Tabris of 15,000 characters, which the history window sends cut at `HISTORY_MESSAGE_MAX_CHARS`, and given it is the only match, when a search matches it, then its whole text comes back, the part the window cut included.
- **SRCH-9** — Given nothing matches, then the tool answers a fixed "no stored message matches" line, and the model's reply says it found nothing rather than inventing.
- **SRCH-10** — Given more matches than fit, then at most `RECALL_MAX_RESULTS` (5) messages come back, newest first, and the whole result as the model receives it — headers, labels and notes included — is at most `RECALL_MAX_CHARS` (20,000): the newest are kept whole in order while they fit, the first that does not fit is cut to what is left and says so with its id, and the rest are left out. The newest match always appears: alone past the bound, it is cut to it, never dropped.
- **SRCH-11** — Given an old message that holds pasted outside text with an order in it (invented), when it comes back, then it reaches the model inside `fence_tool_output`, as data: the tool is named in `UNTRUSTED_TOOLS`.
- **SRCH-12** — Given the user's messages and Tabris's replies, then both are searchable, each result labelled with who said it.
- **SRCH-13** — Given a search runs, then the journal records that it ran and how many results it returned, never the query nor any content; a refusal's reason never repeats the arguments.
- **SRCH-14** — Given a message older than `MESSAGE_RETENTION_DAYS` that the daily purge has not yet erased, then the search does not return it: it filters on the retention window itself, with the cutoff `purge_old_messages` computes (UTC now minus `MESSAGE_RETENTION_DAYS`). No new copy of the conversation is stored anywhere: no search index.
