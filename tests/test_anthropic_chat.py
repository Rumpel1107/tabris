import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import httpx
import pytest
from hypothesis import given, strategies as st

import config
from core import conversation, providers
from core.anthropic_chat import AnthropicChat, system_blocks, translate_messages
from core.prompt import CONTEXT_HEADING, build_system_prompt
from tests import mock_chat
from tests.test_providers import mocked_chain  # noqa: F401  (the fixture, reused)
from tools import probe_models

MODEL = "claude-haiku-5-5"
MARK = {"type": "ephemeral"}
USER = {"role": "user", "content": "hola"}


def _chat(reply=None):
    """The wrapper on a recording transport: returns it and the (host, body) list."""
    requests = []
    transport = httpx.MockTransport(mock_chat.recorder(requests, anthropic_reply=reply))
    return AnthropicChat(api_key="test-key", timeout=15, transport=transport), requests


@pytest.mark.parametrize("language, persona, fact", [
    ("es", "Eres Tabris.", "Vive en Lima"),
    ("en", "You are Tabris.", "Lives in Lima"),
])
def test_the_system_prompt_is_cut_at_its_context_block_and_only_the_stable_part_is_marked(language, persona, fact):
    prompt = build_system_prompt(persona, [{"id": 1, "content": fact}], language, "Lena",
                                 now=datetime(2026, 7, 1, 10, 35, tzinfo=timezone.utc))
    chat, requests = _chat()
    chat.create(model=MODEL, messages=[{"role": "system", "content": prompt}, USER])
    stable, volatile = requests[0][1]["system"]
    cut = prompt.rfind(CONTEXT_HEADING)
    assert stable == {"type": "text", "text": prompt[:cut].rstrip(), "cache_control": MARK}
    assert volatile == {"type": "text", "text": prompt[cut:]}
    assert fact in stable["text"] and "2026" in volatile["text"]


FACT_LINE = 'Escribió "## Current context" en su cuaderno / Wrote "## Current context" in her notebook'


@pytest.mark.parametrize("text, expected", [
    ("Eres Tabris.", [{"type": "text", "text": "Eres Tabris.", "cache_control": MARK}]),
    ("  \n## Current context\nDate", [{"type": "text", "text": "  \n## Current context\nDate"}]),
    ("## Current context\nDate", [{"type": "text", "text": "## Current context\nDate"}]),
    (f"Persona\n- {FACT_LINE}\n\n## Current context\nDate", [
        {"type": "text", "text": f"Persona\n- {FACT_LINE}", "cache_control": MARK},
        {"type": "text", "text": "## Current context\nDate"}]),
    (" \n ", []),
])
def test_system_blocks_at_its_edges(text, expected):
    assert system_blocks(text) == expected


def test_a_blank_system_message_sends_no_system_key():
    chat, requests = _chat()
    chat.create(model=MODEL, messages=[{"role": "system", "content": " \n"}, USER])
    assert "system" not in requests[0][1]


TEXTS = st.lists(st.sampled_from([CONTEXT_HEADING, "persona", "a", " ", "\n", ""]), max_size=6).map("".join)
TURNS = st.lists(st.tuples(st.sampled_from(["user", "assistant"]), st.sampled_from(["hola", "hi", "", " ", "\n"])))


@given(system=TEXTS, turns=TURNS)
def test_translation_drops_blank_messages_and_cuts_the_system_text_at_its_last_heading(system, turns):
    messages = [{"role": "system", "content": system}] + [{"role": r, "content": t} for r, t in turns]
    blocks, translated = translate_messages(messages)
    assert translated == [{"role": r, "content": t} for r, t in turns if t.strip()]
    cut = system.rfind(CONTEXT_HEADING)
    if not system.strip():
        assert blocks == []
    elif cut == -1 or not system[:cut].strip():
        assert [block["text"] for block in blocks] == [system]
    else:
        assert [block["text"] for block in blocks] == [system[:cut].rstrip(), system[cut:]]
    assert sum("cache_control" in block for block in blocks) <= 1


@pytest.mark.parametrize("usage, expected", [
    ({"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20, "output_tokens": 5},
     (130, 5, 135, 100)),
    ({"input_tokens": 10, "cache_read_input_tokens": None, "cache_creation_input_tokens": None, "output_tokens": 5},
     (10, 5, 15, 0)),
])
def test_usage_comes_back_in_the_openai_shape_with_cache_reads_in_the_prompt(usage, expected):
    chat, _ = _chat((200, mock_chat.anthropic_message(usage=usage)))
    got = chat.create(model=MODEL, messages=[USER]).usage
    assert (got.prompt_tokens, got.completion_tokens, got.total_tokens,
            got.prompt_tokens_details.cached_tokens) == expected


@pytest.mark.parametrize("text", ["Hasta aquí", "Up to here"])
def test_a_reply_cut_at_max_tokens_is_a_length_finish_with_its_text_kept(text):
    chat, _ = _chat((200, mock_chat.anthropic_message(text, stop_reason="max_tokens")))
    choice = chat.create(model=MODEL, messages=[USER]).choices[0]
    assert (choice.finish_reason, choice.message.content) == ("length", text)


@pytest.mark.parametrize("blank_part", [[], [{"type": "text", "text": "  "}]])
def test_a_data_url_image_reaches_claude_as_a_base64_block_after_the_text(blank_part):
    user = probe_models.probe_messages(0)[-1]
    text, image = user["content"]
    url = image["image_url"]["url"]
    chat, requests = _chat()
    messages = [{"role": "user", "content": [text, *blank_part, image]}]
    completion = chat.create(model=MODEL, messages=messages)
    assert requests[0][1]["messages"] == [{"role": "user", "content": [
        {"type": "text", "text": text["text"]},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": url.split(",", 1)[1]}}]}]
    assert completion.choices[0].message.content == "hola"


def test_an_empty_tool_list_and_its_choice_are_left_out_of_the_call():
    chat, requests = _chat()
    chat.create(model=MODEL, messages=[USER], tools=[], tool_choice="auto")
    assert not {"tools", "tool_choice"} & requests[0][1].keys()


BARE_TOOL = {"type": "function", "function": {"name": "noop"}}
SEARCH = conversation.WEB_SEARCH_TOOL["function"]
THINKING = {"type": "thinking", "thinking": "hmm", "signature": "sig"}
REDACTED = {"type": "redacted_thinking", "data": "enc"}


def _use(call_id, name, **arguments):
    return {"type": "tool_use", "id": call_id, "name": name, "input": arguments}


def _calls(*names):
    """Another provider's tool calls, as dicts: arguments are a JSON string, c1 and c2 as ids."""
    return [{"id": f"c{n}", "type": "function", "function": {"name": "web_search", "arguments": args}}
            for n, args in enumerate(names, 1)]


def _tool_turn(text, query, stop_reason="tool_use", extra=()):
    content = [THINKING, *extra, {"type": "text", "text": text}, _use("c1", "web_search", query=query),
               _use("c2", "web_fetch", url="https://example.com/a")]
    return 200, mock_chat.anthropic_message(content=content, stop_reason=stop_reason)


@pytest.mark.parametrize("choice, sent", [
    (None, None), ("auto", {"type": "auto"}), ("none", {"type": "none"}), ("required", {"type": "any"}),
    (conversation.FORCED_SEARCH, {"type": "tool", "name": "web_search"}),
])
def test_tools_and_their_choice_reach_claude_in_its_own_shape(choice, sent):
    chat, requests = _chat()
    chat.create(model=MODEL, messages=[USER], tools=[conversation.WEB_SEARCH_TOOL, BARE_TOOL], tool_choice=choice)
    body = requests[0][1]
    assert body["tools"] == [
        {"name": "web_search", "description": SEARCH["description"], "input_schema": SEARCH["parameters"]},
        {"name": "noop", "input_schema": {"type": "object", "properties": {}}}]
    assert body.get("tool_choice") == sent


def test_an_unknown_choice_is_refused_with_tools_and_never_read_without():
    chat, requests = _chat()
    with pytest.raises(ValueError, match="sometimes"):
        chat.create(model=MODEL, messages=[USER], tools=[conversation.WEB_SEARCH_TOOL], tool_choice="sometimes")
    assert requests == []
    chat.create(model=MODEL, messages=[USER], tools=[], tool_choice="sometimes")
    assert not {"tools", "tool_choice"} & requests[0][1].keys()


@pytest.mark.parametrize("text, query", [("Busco eso", "clima en Málaga"), ("Let me look", "weather in Málaga")])
def test_claude_asking_for_tools_comes_back_as_tool_calls_in_order(text, query):
    chat, _ = _chat(_tool_turn(text, query))
    choice = chat.create(model=MODEL, messages=[USER], tools=[conversation.WEB_SEARCH_TOOL]).choices[0]
    assert (choice.finish_reason, choice.message.content) == ("tool_calls", text)
    got = [(call.id, call.type, call.function.name, call.function.arguments) for call in choice.message.tool_calls]
    assert [(i, t, n, json.loads(a)) for i, t, n, a in got] == [
        ("c1", "function", "web_search", {"query": query}), ("c2", "function", "web_fetch", {"url": "https://example.com/a"})]
    assert "Málaga" in got[0][3]


@pytest.mark.parametrize("text", ["Busco eso", "Let me look"])
def test_tool_blocks_of_a_reply_that_did_not_stop_for_them_are_dropped_and_no_round_is_saved(text):
    chat, requests = _chat([_tool_turn(text, "x", "end_turn"), (200, mock_chat.anthropic_message())])
    choice = chat.create(model=MODEL, messages=[USER]).choices[0]
    assert (choice.finish_reason, choice.message.content, choice.message.tool_calls) == ("stop", text, None)
    chat.create(model=MODEL, messages=[USER, {"role": "assistant", "content": text, "tool_calls": _calls("{}", "{}")}])
    assert requests[1][1]["messages"][1]["content"] == [
        {"type": "text", "text": text}, _use("c1", "web_search"), _use("c2", "web_search")]


@pytest.mark.parametrize("text", ["Busco eso", "Let me look"])
def test_a_round_is_sent_back_with_its_thinking_every_time_and_the_results_in_one_message(text):
    chat, requests = _chat([_tool_turn(text, "clima", extra=[REDACTED]), (200, mock_chat.anthropic_message())])
    first = chat.create(model=MODEL, messages=[USER], tools=[conversation.WEB_SEARCH_TOOL]).choices[0].message
    done = [USER, {"role": "assistant", "content": text, "tool_calls": first.tool_calls},
            {"role": "tool", "tool_call_id": "c1", "content": "r1"}, {"role": "tool", "tool_call_id": "c2", "content": "r2"},
            {"role": "system", "content": conversation.TOOLS_WITHDRAWN}]
    chat.create(model=MODEL, messages=done)
    chat.create(model=MODEL, messages=done)
    assistant = {"role": "assistant", "content": [THINKING, REDACTED, {"type": "text", "text": text},
                                                  _use("c1", "web_search", query="clima"),
                                                  _use("c2", "web_fetch", url="https://example.com/a")]}
    results = {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "c1", "content": "r1"},
        {"type": "tool_result", "tool_use_id": "c2", "content": "r2"},
        {"type": "text", "text": conversation.TOOLS_WITHDRAWN}]}
    assert [request[1]["messages"] for request in requests[1:]] == [[{"role": "user", "content": "hola"}, assistant,
                                                                     results]] * 2


@pytest.mark.parametrize("content, lead", [
    ("Busco", [{"type": "text", "text": "Busco"}]), ("Searching", [{"type": "text", "text": "Searching"}]),
    (None, []), ("  ", []),
])
def test_another_providers_round_is_rebuilt_without_thinking(content, lead):
    chat, requests = _chat()
    calls = _calls('{"query": "x"}', "")
    messages = [USER, {"role": "assistant", "content": content, "tool_calls": calls},
                {"role": "tool", "tool_call_id": "c1", "content": "r1"}, {"role": "tool", "tool_call_id": "c2", "content": "r2"}]
    chat.create(model=MODEL, messages=messages)
    sent = requests[0][1]["messages"]
    assert sent[1] == {"role": "assistant", "content": [*lead, _use("c1", "web_search", query="x"), _use("c2", "web_search")]}
    assert "thinking" not in json.dumps(sent)


@pytest.mark.parametrize("answer", ["Hoy hace 20°", "It is 20° today"])
def test_a_freshness_correction_after_a_plain_answer_goes_as_a_user_text_and_a_blank_one_is_dropped(answer):
    chat, requests = _chat()
    plain = [USER, {"role": "assistant", "content": answer}]
    chat.create(model=MODEL, messages=[*plain, {"role": "system", "content": conversation.FRESHNESS_CORRECTION}])
    assert requests[0][1]["messages"] == [*plain, {"role": "user", "content": [
        {"type": "text", "text": conversation.FRESHNESS_CORRECTION}]}]
    assert translate_messages([*plain, {"role": "system", "content": "  "}])[1] == plain


WORDS = st.sampled_from(["hola", "hi", "Busco", "Searching", "lluvia"])


@st.composite
def turns(draw):
    messages, count = [{"role": "user", "content": draw(WORDS)}], 0
    for with_tools in draw(st.lists(st.booleans(), max_size=4)):
        if not with_tools:
            messages += [{"role": "assistant", "content": draw(WORDS)}, {"role": "system", "content": draw(WORDS)}]
            continue
        ids = [f"c{count + n}" for n in range(draw(st.integers(1, 3)))]
        count += len(ids)
        arguments = [json.dumps({"query": draw(WORDS)}) for _ in ids]
        calls = [{"id": i, "type": "function", "function": {"name": "web_search", "arguments": a}}
                 for i, a in zip(ids, arguments)]
        messages.append({"role": "assistant", "content": draw(WORDS), "tool_calls": calls})
        messages += [{"role": "tool", "tool_call_id": i, "content": draw(WORDS)} for i in ids]
        messages += [{"role": "system", "content": draw(WORDS)} for _ in range(draw(st.integers(0, 2)))]
    return messages


@given(messages=turns())
def test_translated_turns_alternate_and_every_tool_use_is_answered_first_in_the_next_message(messages):
    translated = translate_messages(messages)[1]
    assert all(m["role"] == ("user", "assistant")[i % 2] for i, m in enumerate(translated))
    for i, message in enumerate(translated):
        blocks = message["content"] if message["role"] == "assistant" and isinstance(message["content"], list) else []
        ids = [b["id"] for b in blocks if b["type"] == "tool_use"]
        if ids:
            blocks = translated[i + 1]["content"]
            assert [b["tool_use_id"] for b in blocks[:len(ids)] if b["type"] == "tool_result"] == ids
            assert all(b["type"] == "text" for b in blocks[len(ids):])


REFUSAL_MESSAGE = 'tool_choice: type "tool" and "any" are not supported for this model.'
REFUSED = (400, {"type": "error", "error": {"type": "invalid_request_error", "message": REFUSAL_MESSAGE}})
QUERIES = ["clima en Málaga", "weather in Málaga"]


def _tool_reply(query):
    return 200, mock_chat.anthropic_message(content=[_use("c1", "web_search", query=query)], stop_reason="tool_use")


def _forced(chat, model=MODEL, choice=conversation.FORCED_SEARCH):
    return chat.create(model=model, messages=[USER], tools=[conversation.WEB_SEARCH_TOOL], tool_choice=choice)


@pytest.mark.parametrize("query", QUERIES)
def test_a_forced_choice_retried_with_auto_keeps_the_links_effort(query):
    chat, requests = _chat([REFUSED, _tool_reply(query)])
    chat.create(model=MODEL, messages=[USER], tools=[conversation.WEB_SEARCH_TOOL],
                tool_choice=conversation.FORCED_SEARCH, effort="medium")
    assert [body["tool_choice"] for _, body in requests] == [{"type": "tool", "name": "web_search"}, {"type": "auto"}]
    assert [body["output_config"] for _, body in requests] == [{"effort": "medium"}] * 2


@pytest.mark.parametrize("query", QUERIES)
def test_a_forced_choice_refused_by_a_model_is_retried_with_auto_and_remembered_for_that_model(caplog, query):
    chat, requests = _chat([REFUSED, _tool_reply(query)])
    with caplog.at_level("WARNING", logger="core.anthropic_chat"):
        [call] = _forced(chat).choices[0].message.tool_calls
    assert json.loads(call.function.arguments) == {"query": query}
    assert [body["tool_choice"] for _, body in requests] == [{"type": "tool", "name": "web_search"}, {"type": "auto"}]
    assert MODEL in caplog.text and REFUSAL_MESSAGE in caplog.text
    caplog.clear()
    with caplog.at_level("WARNING", logger="core.anthropic_chat"):
        _forced(chat)
    assert [body["tool_choice"] for _, body in requests[2:]] == [{"type": "auto"}]
    assert "sent with auto" in caplog.text
    _forced(chat, "claude-sonnet-5-5", "required")
    assert requests[3][1]["tool_choice"] == {"type": "any"}


@pytest.mark.parametrize("query", QUERIES)
def test_a_forced_search_refused_by_claude_is_answered_by_claude_and_never_reaches_the_next_link(mocked_chain, query):
    requests = mocked_chain([config.model_link("anthropic:claude-sonnet-5-5"), config.model_link("deepseek:model-b")],
                            anthropic_reply=[REFUSED, _tool_reply(query)])
    answer = providers.chat("general", [USER], tools=[conversation.WEB_SEARCH_TOOL],
                            tool_choice=conversation.FORCED_SEARCH)
    assert json.loads(answer.tool_calls[0].function.arguments) == {"query": query}
    assert {host for host, _ in requests} == {"api.anthropic.com"}


@pytest.mark.parametrize("stop_reason, text", [("max_tokens", "Voy a buscar"), ("model_context_window_exceeded", "I'll search")])
def test_a_reply_cut_off_while_asking_for_a_tool_fails_the_link_and_the_next_answers(mocked_chain, caplog, stop_reason, text):
    content = [{"type": "text", "text": text}, _use("c1", "web_search", query="x")]
    mocked_chain([config.model_link("anthropic:claude-haiku-5-5"), config.model_link("deepseek:model-b")],
                 anthropic_reply=(200, mock_chat.anthropic_message(content=content, stop_reason=stop_reason)))
    with caplog.at_level("WARNING", logger="core.providers"):
        answer = providers.chat("general", [USER], tools=[conversation.WEB_SEARCH_TOOL])
    assert answer.content == "hello"
    assert "anthropic" in caplog.text and "finish reason length" in caplog.text


@pytest.mark.parametrize("answer, query", [("Mañana llueve", "lluvia mañana"), ("Rain tomorrow", "rain tomorrow")])
def test_a_turn_with_a_search_on_the_claude_link_answers_from_the_results(mocked_chain, monkeypatch, answer, query):
    reply = mock_chat.anthropic_message(content=[_use("toolu_1", "web_search", query=query)], stop_reason="tool_use")
    requests = mocked_chain([config.model_link("anthropic:claude-haiku-5-5")],
                            anthropic_reply=[(200, reply), (200, mock_chat.anthropic_message(answer))])
    monkeypatch.setattr(conversation, "web_search", lambda query, max_results=5, budget=None: "lluvia / rain")
    result = conversation.run_with_tools("general", [USER], [conversation.WEB_SEARCH_TOOL])
    assert result.reply == answer
    [block] = requests[1][1]["messages"][-1]["content"]
    assert (block["type"], block["tool_use_id"]) == ("tool_result", "toolu_1")
    assert "lluvia / rain" in str(block["content"])
