import config
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import httpx
import pytest
import unittest
from types import SimpleNamespace
from urllib.parse import urlparse
from core import providers
from tests import mock_chat
from core.providers import chat
from unittest.mock import ANY, MagicMock, patch


class TestProvidersChat(unittest.TestCase):
    
    @patch("core.providers._call_provider")
    def test_primary_succeeds(self, mock_call):
        mock_call.return_value = "respuesta del primario"
        result = chat("router", [{"role": "user", "content": "hola"}])
        self.assertEqual(result, "respuesta del primario")
        mock_call.assert_called_once()
    
    @patch("core.providers._call_provider")
    def test_fallback_used_when_primary_fails(self, mock_call):
        mock_call.side_effect = [Exception("primario caido"), "respuesta del respaldo"]
        result = chat("router", [{"role": "user", "content": "hola"}])
        self.assertEqual(result, "respuesta del respaldo")
        self.assertEqual(mock_call.call_count, 2)
    
    @patch("core.providers._call_provider", side_effect=Exception("todos caidos"))
    def test_all_providers_fail(self, mock_call):
        with self.assertRaises(RuntimeError):
            chat("router", [{"role": "user", "content": "hola"}])

    @patch("core.providers._call_provider")
    def test_passes_the_role_temperature(self, mock_call):
        chat("router", [{"role": "user", "content": "hola"}])
        self.assertEqual(
            mock_call.call_args[1]["temperature"],
            config.AGENT_ROLES["router"]["temperature"],
        )

    @patch("core.providers._call_provider")
    def test_fallback_logs_warning(self, mock_call):
        mock_call.side_effect = [Exception("primario caido"), "respuesta del respaldo"]
        with self.assertLogs("core.providers", level="WARNING") as log:
            chat("router", [{"role": "user", "content": "hola"}])
        self.assertIn("primario caido", log.output[0])

class TestGetClient(unittest.TestCase):
    def setUp(self):
        providers._clients.clear()
    
    @patch("core.providers.OpenAI")
    def test_builds_client_with_timeout(self, mock_openai_class):
        providers._get_client("groq")
        mock_openai_class.assert_called_once_with(
            base_url=providers.PROVIDER_CONFIG["groq"]["base_url"],
            api_key=providers.PROVIDER_CONFIG["groq"]["api_key"],
            timeout=config.PROVIDER_TIMEOUT,
            max_retries=0,
            http_client=ANY,
        )
    
    @patch("core.providers.OpenAI")
    def test_reuses_cached_client(self, mock_openai_class):
        first = providers._get_client("groq")
        second = providers._get_client("groq")
        self.assertIs(first, second)
        mock_openai_class.assert_called_once()

class TestCallProvider(unittest.TestCase):
    
    @patch("core.providers._get_client")
    def test_returns_content_when_no_tool_calls(self, mock_get_client):
        mock_message = MagicMock(content="hola", tool_calls=None)
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=mock_message)]
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_get_client.return_value = mock_client
        
        result = providers._call_provider(
            "groq", "llama-3.3-70b-versatile", [{"role": "user", "content": "hola"}]
        )
        
        self.assertEqual(result, providers.ChatResponse(content="hola", tool_calls=None))
    
    @patch("core.providers._get_client")
    def test_passes_tools_to_api(self, mock_get_client):
        mock_message = MagicMock(content="ok", tool_calls=None)
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=mock_message)]
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_get_client.return_value = mock_client
        
        tools = [{"type": "function", "function": {"name": "web_search", "parameters": {}}}]
        providers._call_provider(
            "groq", "llama-3.3-70b-versatile", [{"role": "user", "content": "hola"}], tools=tools
        )
        
        mock_client.chat.completions.create.assert_called_once_with(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": "hola"}],
            tools=tools,
        )


@patch("core.providers._call_provider")
def test_chat_passes_a_roles_own_timeout(mock_call):
    chat("vision", [{"role": "user", "content": "hola"}])
    assert mock_call.call_args[1]["timeout"] == config.AGENT_ROLES["vision"]["timeout"]


@patch("core.providers._call_provider")
def test_chat_leaves_the_timeout_unset_for_a_role_that_declares_none(mock_call):
    chat("router", [{"role": "user", "content": "hola"}])
    assert mock_call.call_args[1]["timeout"] is None


@patch("core.providers._get_client")
def test_call_provider_omits_the_timeout_rather_than_sending_null(mock_get_client):
    providers._call_provider("groq", "m", [{"role": "user", "content": "hola"}])
    assert "timeout" not in mock_get_client.return_value.chat.completions.create.call_args[1]


@patch("core.providers._get_client")
def test_call_provider_sends_the_timeout_it_was_given(mock_get_client):
    providers._call_provider("groq", "m", [{"role": "user", "content": "hola"}], timeout=40)
    assert mock_get_client.return_value.chat.completions.create.call_args[1]["timeout"] == 40


FORCED_SEARCH = {"type": "function", "function": {"name": "web_search"}}


@patch("core.providers._get_client")
def test_call_provider_sends_the_tool_choice_it_was_given(mock_get_client):
    providers._call_provider("groq", "m", [{"role": "user", "content": "hola"}], tool_choice=FORCED_SEARCH)
    assert mock_get_client.return_value.chat.completions.create.call_args[1]["tool_choice"] == FORCED_SEARCH


@patch("core.providers._get_client")
def test_call_provider_omits_the_tool_choice_rather_than_sending_null(mock_get_client):
    providers._call_provider("groq", "m", [{"role": "user", "content": "hola"}])
    assert "tool_choice" not in mock_get_client.return_value.chat.completions.create.call_args[1]


@patch("core.providers._call_provider")
def test_chat_passes_the_tool_choice_through(mock_call):
    chat("general", [{"role": "user", "content": "hola"}], tool_choice=FORCED_SEARCH)
    assert mock_call.call_args[1]["tool_choice"] == FORCED_SEARCH


def _completion(content, tool_calls=None):
    choice = SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls), finish_reason="length")
    return SimpleNamespace(choices=[choice])


TWO_LINKS = {"general": {"providers": [{"provider": "groq", "model": "first"}, {"provider": "groq", "model": "second"}]}}


@pytest.mark.parametrize("empty", [None, "", "  \n"])
@patch.dict(config.AGENT_ROLES, TWO_LINKS)
@patch("core.providers._get_client")
def test_an_empty_reply_falls_through_to_the_next_provider(mock_get_client, empty, caplog):
    create = mock_get_client.return_value.chat.completions.create
    create.side_effect = [_completion(empty), _completion("respuesta del respaldo")]
    turn = [{"role": "user", "content": "hola"}, {"role": "tool", "tool_call_id": "c1", "content": "resultados"}]

    with caplog.at_level("WARNING", logger="core.providers"):
        assert chat("general", turn).content == "respuesta del respaldo"

    # the next link writes from what the turn already holds: the searches made are not run again
    assert [call.kwargs["messages"] for call in create.call_args_list] == [turn, turn]
    assert "length" in caplog.text


@patch.dict(config.AGENT_ROLES, TWO_LINKS)
@patch("core.providers._get_client")
def test_a_reply_that_only_asks_for_a_tool_is_not_empty(mock_get_client):
    create = mock_get_client.return_value.chat.completions.create
    create.return_value = _completion(None, tool_calls=["a tool call"])

    assert chat("general", [{"role": "user", "content": "hola"}]).tool_calls == ["a tool call"]
    create.assert_called_once()


@pytest.mark.parametrize("text", ["hola", "hello"])
@patch.dict(config.AGENT_ROLES, TWO_LINKS)
@patch("core.providers._get_client")
def test_chat_raises_empty_reply_when_every_link_answers_empty(mock_get_client, text):
    mock_get_client.return_value.chat.completions.create.return_value = _completion("")

    with pytest.raises(providers.EmptyReply):
        chat("general", [{"role": "user", "content": text}])


@patch.dict(config.AGENT_ROLES, TWO_LINKS)
@patch("core.providers._get_client")
def test_chat_keeps_the_all_failed_error_when_one_link_failed_another_way(mock_get_client):  # guard
    mock_get_client.return_value.chat.completions.create.side_effect = [Exception("primario caido"), _completion("")]

    with pytest.raises(RuntimeError, match="All providers failed"):
        chat("general", [{"role": "user", "content": "hola"}])


@pytest.mark.parametrize("text", ["hola", "hello"])
@patch.dict(config.AGENT_ROLES, {"general": {"providers": []}})
@patch("core.providers._get_client")
def test_a_role_with_no_provider_is_an_error_and_not_an_empty_reply(mock_get_client, text):
    with pytest.raises(RuntimeError):
        chat("general", [{"role": "user", "content": text}])

    mock_get_client.assert_not_called()


@pytest.fixture
def mocked_chain(monkeypatch):
    """Pin `general` to the given links, with every provider's call crossing a recording transport."""
    def pin(links, message_host_failing=None, anthropic_reply=None, headers=None):
        requests = []
        handler = mock_chat.recorder(requests, failing_host=message_host_failing, anthropic_reply=anthropic_reply,
                                     headers=headers)
        monkeypatch.setattr(providers, "_clients", {})
        monkeypatch.setattr(providers, "DeadlineTransport", lambda: httpx.MockTransport(handler))
        for link in links:
            monkeypatch.setitem(providers.PROVIDER_CONFIG[link["provider"]], "api_key", "test-key")
        monkeypatch.setitem(providers.ROLES, "general", {"providers": links, "temperature": 0.7})
        return requests
    return pin


@pytest.mark.parametrize("text", ["¿qué tiempo hace hoy?", "what's the weather today?"])
def test_an_openrouter_call_asks_for_no_data_collection_and_whole_weights_cheapest_first(mocked_chain, text):
    requests = mocked_chain([config.model_link("vendor/model-a")])
    providers.chat("general", [{"role": "user", "content": text}])
    [(host, body)] = requests
    assert host == "openrouter.ai"
    assert body["model"] == "vendor/model-a"
    assert body["provider"] == {"data_collection": "deny", "quantizations": ["fp8", "fp16", "bf16", "fp32", "unknown"],
                                "sort": "price"}


def test_an_openrouter_fallback_after_a_direct_failure_carries_the_preferences(mocked_chain):
    links = [config.model_link("deepseek:model-b"), config.model_link("vendor/model-c")]
    requests = mocked_chain(links, message_host_failing="api.deepseek.com")
    providers.chat("general", [{"role": "user", "content": "what's on my calendar tomorrow?"}])
    assert [host for host, _ in requests] == ["api.deepseek.com", "openrouter.ai"]
    assert "provider" not in requests[0][1]
    assert requests[1][1]["provider"] == mock_chat.PREFERENCES


@pytest.mark.parametrize("provider", ["deepseek", "groq", "gemini"])
def test_guard_a_direct_provider_call_carries_no_provider_preferences(mocked_chain, provider):
    requests = mocked_chain([config.model_link(f"{provider}:model-d")])
    providers.chat("general", [{"role": "user", "content": "¿qué tengo pendiente esta semana?"}])
    [(host, body)] = requests
    assert host == urlparse(providers.PROVIDER_CONFIG[provider]["base_url"]).hostname
    assert "provider" not in body


CHAIN = [config.model_link("anthropic:claude-haiku-5-5"), config.model_link("deepseek:model-b")]


@pytest.mark.parametrize("reply, question", [("Hola, Lena", "¿qué tal?"), ("Hi, Lena", "how are you?")])
def test_a_claude_turn_without_tools_returns_the_text_and_sends_no_temperature(mocked_chain, reply, question):
    requests = mocked_chain(CHAIN[:1], anthropic_reply=(200, mock_chat.anthropic_message(reply)))
    answer = providers.chat("general", [{"role": "system", "content": "Eres Tabris."},
                                        {"role": "user", "content": question}])
    assert (answer.content, answer.tool_calls) == (reply, None)
    [(host, body)] = requests
    assert (host, body["model"], body["max_tokens"]) == ("api.anthropic.com", "claude-haiku-5-5", 8192)
    assert "temperature" not in body and body["messages"] == [{"role": "user", "content": question}]
    assert "output_config" not in body


def test_temperature_is_dropped_by_claude_and_kept_for_the_next_provider(mocked_chain):
    requests = mocked_chain(CHAIN, message_host_failing="api.anthropic.com")
    answer = providers.chat("general", [{"role": "user", "content": "what's on my calendar tomorrow?"}])
    assert answer.content == "hello"
    assert "temperature" not in requests[0][1]
    assert requests[1][1]["temperature"] == 0.7


@pytest.mark.parametrize("text", ["¿qué tiempo hace hoy?", "what's the weather today?"])
def test_a_links_effort_reaches_claude_as_output_config_and_never_the_next_provider(mocked_chain, text):
    links = [{"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium"},
             config.model_link("deepseek:model-b")]
    requests = mocked_chain(links, message_host_failing="api.anthropic.com")
    answer = providers.chat("general", [{"role": "user", "content": text}])
    assert answer.content == "hello"
    assert requests[0][1]["output_config"] == {"effort": "medium"}
    assert "output_config" not in requests[1][1] and "effort" not in requests[1][1]


@pytest.mark.parametrize("row", [
    {"stop_reason": "refusal", "text": "No puedo ayudar con eso"},
    {"stop_reason": "refusal", "text": "I can't help with that"},
    {"content": []},
    {"text": " \n "},
    {"content": [{"type": "thinking", "thinking": "hmm", "signature": "s"}]},
])
def test_a_claude_reply_with_nothing_to_show_falls_through_to_the_next_provider(mocked_chain, caplog, row):
    reply = (200, mock_chat.anthropic_message(**row))
    mocked_chain(CHAIN, anthropic_reply=reply)
    with caplog.at_level("WARNING", logger="core.providers"):
        answer = providers.chat("general", [{"role": "user", "content": "hola"}])
    assert answer.content == "hello"
    assert "anthropic" in caplog.text and "answered with no text and no tool call" in caplog.text
    assert ("finish reason content_filter" in caplog.text) == (row.get("stop_reason") == "refusal")


def test_a_refusal_from_the_only_claude_link_is_an_empty_reply(mocked_chain):
    mocked_chain(CHAIN[:1], anthropic_reply=(200, mock_chat.anthropic_message("I can't", stop_reason="refusal")))
    with pytest.raises(providers.EmptyReply):
        providers.chat("general", [{"role": "user", "content": "hola"}])


@pytest.mark.parametrize("question", ["¿qué ves?", "what do you see?"])
def test_a_key_claude_refuses_is_logged_with_its_status_and_reason_but_never_the_key(mocked_chain, caplog, question):
    body = {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    mocked_chain(CHAIN, anthropic_reply=(401, body))
    with caplog.at_level("WARNING", logger="core.providers"):
        answer = providers.chat("general", [{"role": "user", "content": question}])
    assert answer.content == "hello"
    assert all(word in caplog.text for word in ("anthropic", "401", "invalid x-api-key"))
    assert "test-key" not in caplog.text


if __name__ == "__main__":
    unittest.main()