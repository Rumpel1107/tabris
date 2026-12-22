import config
import logging
from dataclasses import dataclass
from openai import DefaultHttpxClient, OpenAI

from core.anthropic_chat import AnthropicChat
from core.deadline import DeadlineTransport


logger = logging.getLogger(__name__)
ROLES = config.AGENT_ROLES

@dataclass
class ChatResponse:
    content: str | None
    tool_calls: list | None = None

class EmptyReply(Exception):
    """A provider answered with nothing to show and nothing to run."""
    applied = ()

PROVIDER_CONFIG = {
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "api_key": config.DEEPSEEK_API_KEY,
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "api_key": config.GROQ_API_KEY,
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "api_key": config.GEMINI_API_KEY,
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "api_key": config.OPENROUTER_API_KEY,
    },
    "anthropic": {"api": "anthropic", "api_key": config.ANTHROPIC_API_KEY},
}


def extra_body(provider: str) -> dict:
    """Fields a provider's chat call carries beyond what the SDK sends."""
    return {"provider": config.OPENROUTER_PREFERENCES} if provider == "openrouter" else {}


_clients = {}

def _get_client(provider):
    if provider not in _clients:
        settings = PROVIDER_CONFIG[provider]
        if settings.get("api") == "anthropic":
            _clients[provider] = AnthropicChat(
                api_key=settings["api_key"],
                timeout=config.PROVIDER_TIMEOUT,
                transport=DeadlineTransport(),
            )
            return _clients[provider]
        _clients[provider] = OpenAI(
            base_url=settings["base_url"],
            api_key=settings["api_key"],
            timeout=config.PROVIDER_TIMEOUT,
            max_retries=0,  # our own fallback chain already handles a failed provider
            http_client=DefaultHttpxClient(transport=DeadlineTransport()),  # DEF-19
        )
    return _clients[provider]

def _call_provider(provider, model, messages, tools=None, temperature=None, timeout=None, tool_choice=None, effort=None):
    arguments = {"model": model, "messages": messages, "tools": tools}
    arguments.update({
        key: value for key, value in {
            "temperature": temperature, "timeout": timeout, "tool_choice": tool_choice, "effort": effort,
        }.items() if value is not None
    })
    if preferences := extra_body(provider):
        arguments["extra_body"] = preferences
    client = _get_client(provider)
    response = client.chat.completions.create(**arguments)
    message = response.choices[0].message
    if not message.tool_calls and not (message.content or "").strip():
        # no text and no tool asked for is no answer: raised, so the chain goes on to the next link
        reason = getattr(response.choices[0], "finish_reason", None)
        raise EmptyReply(f"{model} answered with no text and no tool call, finish reason {reason}")
    return ChatResponse(content=message.content, tool_calls=message.tool_calls)

def chat(role, messages, tools=None, tool_choice=None):
    attempts = [link for link in ROLES[role]["providers"] if link["provider"] != "decisions"]   # those choose, they never write
    temperature = ROLES[role].get("temperature")
    timeout = ROLES[role].get("timeout")
    last_error = None
    only_empty_replies = bool(attempts)
    for attempt in attempts:
        provider = attempt["provider"]
        model = attempt["model"]
        try:
            return _call_provider(
                provider, model, messages, tools=tools, temperature=temperature, timeout=timeout, tool_choice=tool_choice,
                effort=attempt.get("effort"),
            )
        except Exception as e:
            last_error = e
            only_empty_replies = only_empty_replies and isinstance(e, EmptyReply)
            logger.warning(f"{provider} failed ({e}); trying next fallback...")
    error = f"All providers failed for role '{role}'. Last error: {last_error}"
    if only_empty_replies:
        raise EmptyReply(error)
    raise RuntimeError(error)
