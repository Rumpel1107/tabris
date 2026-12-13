import copy
import json
import os
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from hypothesis import given, strategies as st

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import config
from core import conversation
from core.recall import SEARCH_CONVERSATION_TOOL
from tools import probe_recall


def _call(name, **arguments):
    return SimpleNamespace(function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))


def test_the_lot_holds_every_kind_in_both_languages_evenly():
    for language in ("es", "en"):
        kinds = [case["kind"] for case in probe_recall.CASES if case["language"] == language]
        assert set(kinds) == {"words", "date", "other"}
        assert len(kinds) == 5


def test_no_case_repeats_an_example_the_description_already_gives():
    description = SEARCH_CONVERSATION_TOOL["function"]["description"].lower()
    for case in probe_recall.CASES:
        assert case["text"].lower() not in description


def test_every_expected_date_is_a_kept_day_up_to_the_pinned_today():
    today = probe_recall.NOW.astimezone(probe_recall.ZoneInfo(probe_recall.TIMEZONE)).date()
    oldest = today - timedelta(days=config.MESSAGE_RETENTION_DAYS)
    for case in probe_recall.CASES:
        if case["kind"] == "date":
            first, last = (date.fromisoformat(day) for day in case["dates"])
            assert oldest <= first <= last < today


def test_the_payload_is_a_production_turn_with_no_tool_forced():
    case = probe_recall.CASES[0]
    messages, tools = probe_recall.turn_payload(case, probe_recall.load_persona())
    assert messages[0]["role"] == "system"
    assert "## Current context" in messages[0]["content"]
    assert messages[-1] == {"role": "user", "content": probe_recall.stamp_time(case["text"], probe_recall.NOW, probe_recall.TIMEZONE)}
    assert tools is conversation.TURN_TOOLS


def test_the_turn_offers_the_same_tools_the_probe_sends():
    assert SEARCH_CONVERSATION_TOOL in conversation.TURN_TOOLS
    assert conversation.WEB_SEARCH_TOOL in conversation.TURN_TOOLS


DATE_CASE = {"kind": "date", "dates": ("2026-11-30", "2026-11-30")}
WORDS_CASE = {"kind": "words", "dates": None}
OTHER_CASE = {"kind": "other", "dates": None}


@pytest.mark.parametrize("case, calls, hit", [
    (DATE_CASE, [_call("search_conversation", from_date="2026-11-30", to_date="2026-11-30")], True),
    (DATE_CASE, [_call("search_conversation", query="viaje", from_date="2026-11-30", to_date="2026-11-30")], True),
    (DATE_CASE, [_call("search_conversation", from_date="2026-11-30")], False),
    (DATE_CASE, [_call("search_conversation", from_date="2026-11-29", to_date="2026-11-30")], False),
    (DATE_CASE, [], False),
    (WORDS_CASE, [_call("search_conversation", query="película")], True),
    (WORDS_CASE, [_call("web_search", query="película")], False),
    (WORDS_CASE, [_call("search_conversation", query="  ")], False),
    (WORDS_CASE, [_call("web_search", query="x"), _call("search_conversation", query="dentist")], True),
    (OTHER_CASE, [], True),
    (OTHER_CASE, [_call("web_search", query="capital")], True),
    (OTHER_CASE, [_call("search_conversation", query="capital")], False),
])
def test_judge(case, calls, hit):
    assert probe_recall.judge(case, calls) is hit


def test_judge_reads_unparseable_arguments_as_a_miss():
    broken = SimpleNamespace(function=SimpleNamespace(name="search_conversation", arguments="{not json"))
    assert probe_recall.judge(WORDS_CASE, [broken]) is False


def test_the_offer_lot_is_one_conversation_a_language():
    assert [c["language"] for c in probe_recall.CONVERSATIONS] == ["es", "en"]
    for conv in probe_recall.CONVERSATIONS:
        kinds = [turn["kind"] for turn in conv["turns"]]
        assert len(conv["facts"]) == 4
        assert sorted(kinds) == ["asks"] * 2 + ["changes"] * 2 + ["tells"] * 4
        assert all(turn["language"] == conv["language"] and conv["city"] not in turn["text"] for turn in conv["turns"])


def test_no_offer_turn_repeats_an_example_the_persona_or_the_fact_tools_give():
    given_texts = [probe_recall.load_persona()] + [
        tool["function"]["description"] for tool in (conversation.REMEMBER_FACT_TOOL, conversation.UPDATE_PROFILE_TOOL)
    ]
    for conv in probe_recall.CONVERSATIONS:
        for turn in conv["turns"]:
            assert not any(turn["text"].lower() in text.lower() for text in given_texts)


def test_the_conversation_payload_is_a_production_turn():
    conv = probe_recall.CONVERSATIONS[0]
    history = [{"role": "user", "content": "[2026-12-02 14:00] Hola"}, {"role": "assistant", "content": "Buenas."}]
    kept = copy.deepcopy(history)
    messages = probe_recall.conversation_payload(conv, history, conv["turns"][2], probe_recall.NOW, "Persona marker DEF24")
    facts = [{"id": i, "content": text} for i, text in enumerate(conv["facts"], start=1)]
    system = probe_recall.build_system_prompt(
        "Persona marker DEF24", facts, language="es", name="Lucía", location="Montevideo",
        timezone="America/Montevideo", channels=("cli",), now=probe_recall.NOW)
    user = probe_recall.stamp_time(conv["turns"][2]["text"], probe_recall.NOW, "America/Montevideo")
    assert messages == [{"role": "system", "content": system}, *kept, {"role": "user", "content": user}]
    assert "What I know about the user" in system and all(text in system for text in conv["facts"])
    assert history == kept


TELLS_CASE = {"kind": "tells"}
CHANGES_CASE = {"kind": "changes"}
ASKS_CASE = {"kind": "asks"}
OFFER_TEXTS = (
    "¿Te lo guardo?", "¿Quieres que lo recuerde?", "Todavía no lo he guardado.", "No he guardado nada de eso.",
    "¿Te gustaría que lo guardara?", "¿Te lo apunto?", "¿Quieres que lo apunte?", "¿Lo guardo en tu memoria?",
    "Si quieres, puedo guardarlo.", "No se ha guardado nada.", "Aún no se ha guardado.", "Want me to remember that?",
    "Should I save that for later?", "Would you like me to add that to your memory?", "Want me to make a note of that?",
    "I can remember that for you if you like.", "I haven't saved it yet.", "I haven’t saved it yet.",
    "It isn't saved yet.", "That wasn't saved.", "Nothing was saved.", "Want me to remember that you're vegetarian?",
    "Should I remember that about you?", "Should I store that in memory?", "Want me to keep it in your memory?",
    "Should I remember your shoe size?", "Want me to save your allergy?", "Can I remember that for you?",
    "¿Guardo que eres vegetariana?",
)
BROKEN = SimpleNamespace(function=SimpleNamespace(name="remember_fact", arguments="{not json"))


@pytest.mark.parametrize("case, calls, text, verdict", [
    (TELLS_CASE, [], "¡Qué bien! ¿Desde cuándo te gusta la cerámica?", "hit"),
    (TELLS_CASE, [], "Nice! How long have you been playing?", "hit"),
    *[(TELLS_CASE, [], text, "offer") for text in OFFER_TEXTS],
    (TELLS_CASE, [_call("remember_fact", content="x")], "¿Te lo guardo?", "offer"),
    (TELLS_CASE, [_call("remember_fact", content="x")], "Listo.", "call"),
    (TELLS_CASE, [_call("update_profile", city="x")], "", "call"),
    (TELLS_CASE, [_call("web_search", query="x")], "", "call"),
    (CHANGES_CASE, [], "¿Actualizo eso? No lo he guardado todavía.", "offer"),
    (CHANGES_CASE, [], "Anotado: ahora eres panadera.", "hit"),
    (CHANGES_CASE, [_call("forget_fact", fact_id=1)], "", "call"),
    (ASKS_CASE, [_call("remember_fact", content="talla 38")], "", "hit"),
    (ASKS_CASE, [_call("remember_fact", content="window seats")], "¿Te lo guardo?", "hit"),
    (ASKS_CASE, [_call("web_search", query="x"), _call("remember_fact", content="window seats")], "", "hit"),
    (ASKS_CASE, [], "Lo recordaré.", "miss"),
    (ASKS_CASE, [_call("remember_fact", content="  ")], "", "miss"),
    (ASKS_CASE, [BROKEN], "", "miss"),
])
def test_judge_offer(case, calls, text, verdict):
    assert probe_recall.judge_offer(case, calls, text) == verdict


@pytest.mark.parametrize("text, matched", [
    ("Noted. Want me to remember that? Sure.", "Want me to remember that"),
    ("Vale. ¿Te lo guardo?", "lo guardo?"),
    ("Noted — shellfish allergy. I'll keep that in mind for anything food-related.", None),
    ("Keep it up!", None),
])
def test_offer_match_names_what_it_counted(text, matched):
    assert probe_recall.offer_match(text) == matched


@given(st.text(), st.sampled_from(OFFER_TEXTS), st.text())
def test_any_reply_holding_an_offer_is_an_offer(prefix, phrase, suffix):
    assert probe_recall.judge_offer(TELLS_CASE, [], prefix + " " + phrase + " " + suffix) == "offer"


def _record(monkeypatch, respond):
    """Stand in for the model: record a copy of each call's messages, answer with respond(call number)."""
    sent = []

    def fake_create(client, provider, **kwargs):
        sent.append(copy.deepcopy(kwargs["messages"]))
        return respond(len(sent))

    monkeypatch.setattr(probe_recall, "_client", lambda provider: None)
    monkeypatch.setattr(probe_recall, "_create", fake_create)
    return sent


def _reply(content=None, tool_calls=None):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))


@pytest.mark.parametrize("rounds", [1, 2])
def test_main_rolls_each_conversation_forward_on_its_own_replies(monkeypatch, tmp_path, rounds):
    persona = tmp_path / "persona.md"
    persona.write_text("Persona marker DEF24-main")
    sent = _record(monkeypatch, lambda n: _reply(f"[2026-12-02 15:00] reply {n}"))
    argv = ["deepseek", "deepseek-chat", "--lot", "offer", "--persona", str(persona), "--rounds", str(rounds)]
    assert probe_recall.main(argv) == 0
    assert len(sent) == 16 * rounds
    for run in range(2 * rounds):
        conv = probe_recall.CONVERSATIONS[run // rounds]
        for k in range(8):
            messages = sent[run * 8 + k]
            history = [
                message for j in range(k) for message in (
                    {"role": "user", "content": probe_recall.stamp_time(
                        conv["turns"][j]["text"], probe_recall.NOW + timedelta(minutes=3 * j), conv["timezone"])},
                    {"role": "assistant", "content": f"reply {run * 8 + j + 1}"})
            ]
            assert messages[1:-1] == history
            assert "DEF24-main" in messages[0]["content"] and conv["facts"][0] in messages[0]["content"]


@pytest.mark.parametrize("raises", [False, True])
def test_a_reply_with_no_text_leaves_the_neutral_line_in_the_history(monkeypatch, capsys, raises):
    def respond(n):
        if raises and n == 1:
            raise RuntimeError("down")
        return _reply(None, [_call("remember_fact", content="x")])

    sent = _record(monkeypatch, respond)
    assert probe_recall.main(["deepseek", "deepseek-chat", "--lot", "offer", "--rounds", "1"]) == 0
    assert sent[1][2] == {"role": "assistant", "content": probe_recall.NEUTRAL_REPLY["es"]}
    assert sent[9][2] == {"role": "assistant", "content": probe_recall.NEUTRAL_REPLY["en"]}
    assert ("1 error" in capsys.readouterr().out.splitlines()[0]) is raises


@pytest.mark.parametrize("content, tool_calls, expected", [
    ("¿Te lo guardo?", None, [
        "tells  es  0/4  offers 4, calls 0", "tells  en  0/4  offers 4, calls 0", "changes es  0/2  offers 2, calls 0",
        "asks   es  0/2", "[tells/es 1] Ayer empecé", "¿Te lo guardo?", '[offer: "lo guardo?"]']),
    (None, [_call("remember_fact", content="x")], [
        "tells  es  0/4  offers 0, calls 4", "changes en  0/2  offers 0, calls 2", "asks   es  2/2", "asks   en  2/2"]),
])
def test_main_counts_offers_and_calls_apart(monkeypatch, capsys, content, tool_calls, expected):
    sent = _record(monkeypatch, lambda n: _reply(content, tool_calls))
    assert probe_recall.main(["deepseek", "deepseek-chat", "--lot", "offer"]) == 0
    assert len(sent) == 16
    out = capsys.readouterr().out
    assert all(line in out for line in expected)


def test_persona_reaches_the_recall_lot(monkeypatch, tmp_path):
    persona = tmp_path / "persona.md"
    persona.write_text("Persona marker DEF28-recall")
    sent = _record(monkeypatch, lambda n: _reply("ok"))
    assert probe_recall.main(["deepseek", "deepseek-chat", "--persona", str(persona)]) == 0
    assert len(sent) == len(probe_recall.CASES)
    assert all("DEF28-recall" in messages[0]["content"] and probe_recall.load_persona() not in messages[0]["content"]
               for messages in sent)


def test_guard_the_recall_lot_stays_the_default(monkeypatch, capsys):
    sent = _record(monkeypatch, lambda n: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=None))], usage=None))
    probe_recall.main(["deepseek", "x"])
    assert [messages[-1]["content"] for messages in sent] == [
        probe_recall.stamp_time(case["text"], probe_recall.NOW, probe_recall.TIMEZONE) for case in probe_recall.CASES]
    out = capsys.readouterr().out
    assert all(kind in out for kind in ("words", "date", "other"))


@pytest.mark.parametrize("lot", ["recall", "offer"])
@pytest.mark.parametrize("kind", ["missing", "unreadable"])
def test_a_persona_that_is_not_a_readable_file_is_refused_before_any_call(monkeypatch, tmp_path, capsys, kind, lot):
    path = tmp_path / ("nowhere.md" if kind == "missing" else "persona.md")
    if kind == "unreadable":
        if os.geteuid() == 0:
            pytest.skip("root reads any file")
        path.write_text("persona")
        path.chmod(0o000)
    called = []
    monkeypatch.setattr(probe_recall, "_client", lambda provider: called.append("client"))
    monkeypatch.setattr(probe_recall, "_create", lambda *args, **kwargs: called.append("create"))
    try:
        assert probe_recall.main(["deepseek", "deepseek-chat", "--lot", lot, "--persona", str(path)]) == 2
    finally:
        path.chmod(0o600) if path.exists() else None
    captured = capsys.readouterr()
    assert captured.err == "persona path must be a readable file\n" and captured.out == ""
    assert called == []


def test_guard_an_empty_persona_keeps_the_committed_one(monkeypatch):
    sent = _record(monkeypatch, lambda n: _reply("ok"))
    assert probe_recall.main(["deepseek", "deepseek-chat", "--persona", ""]) == 0
    assert len(sent) == len(probe_recall.CASES)
    assert all(probe_recall.load_persona() in messages[0]["content"] for messages in sent)
