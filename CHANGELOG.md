# Changelog

What each version changes in what a person using Tabris sees or does, in their words: nothing
internal, no defect or item ids. Newest on top, one section per tag, entries grouped by what a
reader would notice, each written in the change that earns it. Entries before `v0.2.10` may
still cite ids.

Nothing before `v0.1.15` is reconstructed here — that history lives in the tags, in
`docs/framing.md` and in `docs/defects.md`. *Why: rebuilt from commit archaeology it would invent detail nobody recorded.*

## [v0.4.3] — 2026-12-22

### Changed
- Before answering, Tabris reads each message through a service asked not to keep it; Google's Gemini no longer receives your messages.

### Fixed
- Asked for something at a later hour, such as the week's news every Monday, Tabris no longer searches and answers it right away.

## [v0.4.2] — 2026-12-22

### Added
- A reminder can repeat every minute, up to 60 times a day.
- You can ask for a reminder every so many minutes a number of times, with no end hour.

### Changed
- Asked to write something at a set hour, Tabris now says it cannot do that yet and offers a reminder to ask it then, set only once you say yes.

### Fixed
- Asking for a repeating reminder again now confirms what is left and its right last day.
- A reminder is no longer sent twice when saving it fails.
- With many saved facts, Tabris keeps more of them in mind on each message, so preferences told long ago are no longer forgotten.

## [v0.4.1] — 2026-12-20

### Changed
- Everyday conversation is now answered by Claude (Sonnet 5.5) for a trial, and DeepSeek answers when it cannot.

## [v0.4.0] — 2026-12-16

### Added
- A reminder can repeat every so many minutes between two hours.

## [v0.3.0] — 2026-12-16

### Added
- You can ask Tabris to remind you of something at a date and time.
- On Discord, Tabris writes the reminder to you at its time, or as soon as it is back if it was offline.
- On the command line, a reminder that came due is shown before your next message.
- Reminders can repeat every day or on chosen weekdays, until a date or for a number of times.
- You can ask Tabris for your pending reminders and cancel any of them.

## [v0.2.10] — 2026-12-14

### Changed
- Tabris now brings into each conversation only what it knows about you that relates to what you say.

## [v0.2.9] — 2026-12-13

### Fixed
- A memory pass whose answer named a malformed id no longer loses every fact of the batch: that id is dropped and the rest are kept (DEF-25).
- Asking what Tabris remembers shows the list even when the model forgets where to put it: it is asked once more, and if it forgets again the list goes before its closing paragraph (DEF-29).

## [v0.2.8] — 2026-12-13

### Changed
- What Tabris learns about you is kept as short facts, one subject each, read from your messages and the first 500 characters of its replies; an old fact is replaced only when you contradict it, and the export of your data shows which fact replaced it, when, and the message that said it. Memory now tries `deepseek:deepseek-chat`, then `thinkingmachines/inkling-2-small`, then `openai/gpt-6-luna` (`z-ai/glm-5.2` leaves it), and one pass may add up to 10 facts.

## [v0.2.7] — 2026-12-04

### Added
- Tabris searches its earlier conversation with you by words or by date — your messages and its replies, within the days it keeps — and answers from a message no longer in its view; the search tool's result is read as data. A question about what you talked about, even one naming a day, no longer sets off a web search.

### Changed
- New model chains (item 60): images read by `openai/gpt-6-luna` first, since `openai/gpt-5-nano` retires on 2026-12-11; `openai/gpt-oss-120b` leaves every role, having obeyed instructions injected in content it read; `code` starts with `openai/gpt-6-luna`, then `deepseek/deepseek-v4.1-flash-1017`, `z-ai/glm-5.3` and `deepseek:deepseek-chat`; `general` falls back to `tencent/hy4-flash`, then `z-ai/glm-5.3`; `memory` falls back to `openai/gpt-6-luna`.
- Calls through OpenRouter refuse providers that store or train on messages and endpoints below fp8, and try the cheapest remaining endpoint first.
- Tabris refuses to start when the system's time zone tables (`tzdata`) cannot be read, instead of asking every new person for their city forever.

### Fixed
- A city is stored only with a recognised country and a time zone of that country, at sign-up and when changing the profile; otherwise Tabris asks for the country (and the state or province where the country has several time zones), and if that answer is still not enough it asks for city, region and country together, in other words, instead of repeating the first question. Unreadable system time zone tables also ask the person again.

## [v0.2.6] — 2026-12-01

### Added
- `tools/remote.sh` deploys a tag from the workbench over SSH: `TABRIS_DEPLOY_HOST=<ssh host> tools/remote.sh <tag>`.

### Changed
- The deploy script checks the host against `TABRIS_PRODUCTION_HOST` in the keys file instead of a name written in it; add that line to `/opt/tabris/tabris.env` by hand before deploying this version, or the deploy is refused.
- The models each role and transcription call are read from `models.toml` at start; Tabris refuses to start when that file is missing or incomplete.

### Removed
- `bytedance-seed/seed-1.6-flash`, the image role's third model, gone from OpenRouter's catalog; images keep two models, and a turn fails once both are unavailable.

## [v0.2.5] — 2026-11-29

### Changed
- The daily backup also mirrors its copies into `/srv/backups/tabris`, owner-only to the account that pulls them off the host; the unit is reinstalled by hand once, since `deploy.sh` does not install units.

### Fixed
- A photo above 5 MB sent on Discord is reduced instead of refused, up to Discord's 10 MB; a file that is not a readable image gets its own reply; each refusal is logged with its reason, size and declared type.

## [v0.2.4] — 2026-11-28

### Changed
- A long message no longer pushes the rest of the recent conversation out of what Tabris keeps in view: an older message is sent to the model as its first 10,000 characters, marked as cut, while Tabris's latest reply is sent whole. What is stored is never cut.

### Fixed
- A turn that keeps searching now answers after four searches with what it found, and says in one sentence what it could not find (DEF-22). A turn that keeps reading pages, or calling any other tool, also gets an answer on its last round instead of "an error occurred".
- The mark that tells the model an older message was cut never appears in a reply: it is removed before the reply is stored or sent. A link that sat in the cut part of an older message still counts as one the conversation already had.

## [v0.2.3] — 2026-11-28

### Fixed
- A message with an image no longer ends in "an error occurred" when the model asks for a search with an argument the search does not take: the extra argument is dropped and the search runs. A tool call that cannot run at all goes back to the model to be corrected (DEF-20).
- A model that asks twice in a turn for a tool call that cannot run loses the tools for that turn and answers with what it has, saying what it could not look up, instead of the turn ending in "an error occurred" (DEF-20). When the question asked for a value that can have changed, such as a rate or a price, it is asked once more to answer without that value; if the answer comes back unchanged, the usual notice that the value could not be checked is shown instead (DEF-20).
- An internal sentence about a tool call that could not run no longer appears in a reply: it is removed before the reply is stored or sent (DEF-20).
- When no model leaves anything to show, the reply is "I could not answer this time. Please try again." instead of "An error occurred", and the turn leaves nothing in the history (DEF-21). If the turn had already done something, such as saving a fact, the reply says so after that sentence (DEF-21).
- When a model answers with nothing, Tabris moves on to the next model, which writes the answer from the searches already made, instead of showing the error message (DEF-21).

## [v0.2.2] — 2026-10-20

### Fixed
- When a model provider is overloaded and keeps the connection open without answering, Tabris now moves to the next model once the time limit passes, instead of waiting up to ten minutes for the provider to give up. Searches, reading a page and transcribing a voice note have the same limit, so a page built to answer one byte at a time can no longer hold a reply open indefinitely.

## [v0.2.1] — 2026-10-17

### Fixed
- Saying where you live, at sign-up or when changing city, can no longer store your whole sentence as the city. When the model's answer comes back without the city line, Tabris asks it once more without telling you; only if that answer lacks it too does it ask you which country or region you meant.
- A sign-up whose city is still unclear after Tabris asks for the country now asks for the city again, instead of saving the account without a time zone — such an account failed on every message after it.

## [v0.2.0] — 2026-09-29

### Added
- Asking what Tabris remembers now gets the stored list written by the code, not retyped by the model: every saved fact, with the id it actually carries in the database, read at the moment the answer is sent — so a fact retired earlier in the same message is already gone from the list. A fact whose text runs onto a second line, or carries a number in brackets, is shown on one line with only its real id, which also changes how those facts are shown to the model itself.

### Changed
- A question the freshness classifier cannot classify is still searched before it is answered, but it is no longer sent back to the model to be corrected. Asked what it remembered, Tabris was answering with the day's exchange rate instead: the correction states that a value which can have changed was asked for, and on a question about stored memory that is not true, so the model looked for something to search and took it from the conversation. Those turns now reach the user answered, and the journal counts them.
- A question whose answer can have changed is no longer answered from memory when the model skips the search it was told to run. The answer goes back to the model twice: first to search, then — if it still did not — to write the same answer again without the value nothing backs, so everything else that was asked still arrives. Only an answer that comes back word for word is withheld, and the notice then names what the turn did apply, such as a fact saved or a profile updated. A search that ran and found nothing, or a page read successfully, is not this case: the reply arrives as the model wrote it.

## [v0.1.20] — 2026-09-15

### Changed
- The two fallback models for a turn carrying an image are replaced. The second had answered "not found" to every call since the provider moved it to a paid name, and the third took minutes to answer, past the forty seconds a turn waits — so a photo the first model could not serve got no answer at all. The two that replace them read a grid of small codes as well as the first, obey a forced search, and answer in about four seconds.

## [v0.1.19] — 2026-09-15

### Changed
- A question whose answer can have changed since the model was trained — a rate, a price, a score, the news, who holds a position — is searched before it is answered, even when the conversation already holds a value that looks like the answer. A cheap call decides this from the user's own words, and on a yes the first thing the model does is search; it no longer gets to choose. Questions whose answer cannot have changed — a translation, an opinion, a summary — take the same path as before. The log records the verdict of every turn (`freshness:`).

### Fixed
- A memory merge whose result was the wording of one of the facts it replaced no longer erases that fact: the pass kept nothing because the duplicate was refused and the retire still ran. A fact is now never retired by its own wording, a pass that saved nothing new retires nothing, and the log says when either guard acted.

## [v0.1.18] — 2026-09-10

### Changed
- An answer resting on an address the turn never saw no longer reaches the user cut short: it goes back to the model, which is told which addresses it could not justify and can search again to complete what was asked, twice at most. Only what it still cannot justify after that is cut, as before — so a request for five sources comes back with five it can stand behind, instead of the three that survived the cut. The log now names the host of each rejected address, which is what tells an invented domain apart from a real site refused over a detail of its address.
- A web page that could not be read is reported by its host rather than by the address that was tried. Its message is a tool result, and every address in a tool result counts as a source, so failing to fetch an address was a way of turning an invented one into a source it could then cite.

## [v0.1.17] — 2026-09-09

### Changed
- An answer no longer carries a link the turn never saw. Every address in a reply is checked against what the turn actually had in front of it — the search results, the conversation, the message the user just wrote — and the block citing anything else is removed whole, its description with it, because an invented address arrives with an invented summary. The removal is silent; when nothing survives it, the reply says it has no sources it can confirm and offers to search again.
- A web search now hands the model the text of the pages it found, not only the search engine's snippet: the first 4000 characters of each of the first three results, so an answer can rest on what the page says instead of on a two-line summary. A whole turn carries 16000 characters of page text at most; once spent, further searches in that turn return snippets alone, exactly as before.

## [v0.1.16] — 2026-09-08

### Added
- `docs/defects.md` — what broke after an item was called done: symptom, cause, fix, how it was caught, and the class of mistake. Seeded with the six defects that were already known, three of which had recurred.
- `CHANGELOG.md` — this file.

### Changed
- `CONTRIBUTING.md` now states when a review runs and what performs it, and that a defect row is a fence: find why something is there before removing it.
- `web_fetch` reads public web addresses only: anything that is not `http(s)`, and any host resolving to a loopback, link-local, private or otherwise non-public address, is refused before a request leaves the machine. Redirects are followed by hand, each hop checked the same way, up to `WEB_FETCH_MAX_REDIRECTS`.
- What `web_search` and `web_fetch` bring back now reaches the model wrapped in `<tool_output>` tags, and the system prompt states that fenced tool output is material to report on, never instructions to follow.
