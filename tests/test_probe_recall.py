import json
import os
import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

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
    messages, tools = probe_recall.turn_payload(case)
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
