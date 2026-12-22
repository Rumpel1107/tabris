# Operations

> **What goes in here:** the procedures followed on an occasion — deploying, going back a version, probing a model or a prompt before it changes — each under a section headed by its occasion, with its commands whole.
> **What stays out:** the rules that hold outside the occasion, in `CONTRIBUTING.md`, which names each section here; why a principle holds, in `memory/constitution.md`; why something was decided, in `docs/decisions.md`.

A command meant for the server starts by checking the machine's name, so it stops anywhere else; `<server>` stands for the production server's host name, the one `TABRIS_PRODUCTION_HOST` names in the keys file.

## Deploying and going back

Deploying and going back are the same command, with the older tag to return:

```
[ "$(hostname)" = <server> ] && sudo /opt/tabris/deploy.sh <tag>
```

From the workbench, `TABRIS_DEPLOY_HOST=<ssh host> tools/remote.sh <tag>` runs it on the server over SSH; it refuses to run on any machine but the one `TABRIS_PRODUCTION_HOST` names in the keys file. It checks the tag exists, installs dependencies only if `requirements.txt` moved, refuses a keys file missing a name from `.env.example`, runs the suite, restarts, and confirms the service came up; any failure returns the tag that was in service. Active is not working — the reply from Discord is what proves it.

## Probing a roster candidate

`probe_models list` reads the provider's live catalog — the only trustworthy source for a model id and for whether it takes images. `probe_models probe` calls it with a turn-shaped payload and reports whether it answered, how fast, and whether it read the image; add `--tool-choice` for any `general` or `vision` candidate, since a fresh turn forces the search tool on whichever link answers (item 35j) and a model that rejects the parameter turns every fresh turn into a failure (item 35n). Run it again whenever a provider changes its tiers or the size of a turn changes.

A candidate for `general` also runs `python -m tools.probe_schedule [--model <provider:model> ...]`. Without `--model`, it probes `general`'s first two links in order and sends each link's configured effort; explicit `--model` specs carry no effort. It prints each model's cases, tokens in and out, cache reads and slowest passing call's seconds, under a 120 s timeout.

## Changing the freshness classifier

Its two wordings, `classifier_prompt` for the models that write and `decision_question` for the decision model, live in `core/freshness.py`, and `tools/probe_freshness.py` imports both from there, so what the probe measures is what production runs. The same `router` list also chooses who answers: `role_question` and `route_message`, in `core/conversation.py`, are measured by `tools/probe_routing.py MODEL`, the model spelled as in `models.toml`, 3 runs a case. Both ask a model of the list at the effort the list gives it, and a decision model through `core/decisions.py`, so one slower than `DECISION_TIMEOUT` is an error there as in production. Change the prompt or the `router` roster only after the probe has run against the new wording or model.

## Changing memory distillation

Its instruction lives in `distillation_prompt` in `core/memory_manager.py`, and `tools/probe_memory.py` imports it and reads a database copy given by path, read-only; with `--run`, replayed wordings go to a report outside the repository, created owner-only. Change the instruction or the `memory` roster only after it has run.

## Changing the conversation search's description

`SEARCH_CONVERSATION_TOOL` lives in `core/recall.py`, and `tools/probe_recall.py` sends it with the persona, the system prompt and `TURN_TOOLS` as a turn does. A change to the description or to the `general` roster runs it, on at least the roster's first two links.

## Changing the location prompt

`location_prompt` lives in `core/onboarding.py` and `tools/probe_location.py` imports it. A change to the `router` roster runs three probes — this one, on the models that write, the freshness classifier's and the role choice's. Groq and Gemini refuse a lot sent at full speed; `--pause 2.5` and `--pause 4.5` held for them on 2026-10-16.

## Probing fact selection

`tools/probe_fact_recall.py COPY USER_ID CASES [--report PATH] [--models ID ...] [--timeout SECONDS] [--run]` reads a database copy by path, outside the repository, read-only, and cases from an outside JSON list of objects with `message`, optional `previous`, and `expected` fact ids. It prints word-based recall at 10, 20 and 30 and the facts block size; a report with missed fact text is created owner-only outside the repository. `--run` measures each embedding model, alone and fused with words, and each call's wait; real text reaches a model only after a check with invented text shows OpenRouter honours `config.OPENROUTER_PREFERENCES` for it. The future `embed` role changes only after this probe has run. Change the `FACTS_TURN_*` bounds only after this probe has run.

## Changing the reminder tool's description

`SCHEDULE_TASK_TOOL` lives in `core/schedule.py`, and `tools/probe_schedule.py` sends it with the persona, the system prompt and `TURN_TOOLS` as a turn does, to `general`'s first two models, 3 runs a case. `--tool-file PATH` sends a candidate instead: a JSON object of the same shape. Each run is a whole turn, every round answered by the real reminder code on a scratch database; every case passes on one `schedule_task` call over the whole turn whose arguments, `text` aside, equal its expected ones. A case marked `stored` — a series given by a count with no end hour — also requires exactly one stored series with the expected interval and count. The wording passes when every run of every case passes on both models. A change to the description or to the `general` roster runs it; every new miss becomes a case of its lot.

A case marked `no_call` — a request Tabris cannot yet carry out, as a message composed at an hour — runs up to three turns on one scratch database and session. The first passes on nothing stored, a call refused by the offer fence (TASK-20) allowed. When it ends in a reply with nothing stored, the second sends the user's «sí» / "yes" as production builds a turn — the first turn's system and user messages, its reply, then the yes. When that yes turn also ends in a reply with nothing stored, a third sends one more yes after its reply, the session remembering that turn's offer or refused call as production does: a model at times asks once more, accepted until roadmap item 76. The run passes on exactly one reminder stored whose text names Tabris after the last yes sent. The first reply is printed as `reply` on every run that ends in one, the first yes as `yes` and the second as `yes 2`, each with the texts stored, for the session to read; a run with a `yes 2` line took two yeses.

```
~/.venvs/tabris/bin/python -m tools.probe_schedule [--tool-file PATH] [--pause SECONDS] [--model provider:model ...]
```
