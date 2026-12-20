import json
import logging
import threading
import time
from types import SimpleNamespace

import anthropic
import httpx
from anthropic.types import Message
from openai.types.chat import ChatCompletion, ChatCompletionMessageFunctionToolCall

from core.prompt import CONTEXT_HEADING


logger = logging.getLogger(__name__)
BASE_URL = "https://api.anthropic.com"
MAX_TOKENS = 8192
THINKING_TTL = 600
_FORCED_CHOICE_REFUSAL = ("tool_choice", "not supported")
_FINISH = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "tool_use": "tool_calls",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "refusal": "content_filter",
}


def _now() -> float:
    return time.monotonic()


def _refuses_forced_choice(error: Exception) -> bool:
    body = getattr(error, "body", None)
    details = body.get("error") if isinstance(body, dict) else None
    message = details.get("message") if isinstance(details, dict) else None
    return isinstance(message, str) and all(word in message.lower() for word in _FORCED_CHOICE_REFUSAL)


class AnthropicChat:
    """Expose Anthropic's Messages API through an OpenAI-shaped chat client."""

    def __init__(self, api_key: str | None, timeout: float, transport: httpx.BaseTransport,
                 *, retry_forced_choice: bool = True) -> None:
        """Build the SDK client with explicit credentials and transport settings."""
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self._client = anthropic.Anthropic(
            api_key=api_key,
            base_url=BASE_URL,
            timeout=timeout,
            max_retries=0,
            http_client=anthropic.DefaultHttpxClient(transport=transport),
        )
        self._rounds: dict[str, tuple[float, list[dict]]] = {}
        self._lock = threading.Lock()
        self.retry_forced_choice = retry_forced_choice
        self._auto_only: set[str] = set()
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(
        self, *, model: str, messages: list[dict], tools: list | None = None,
        tool_choice: str | dict | None = None, temperature: float | None = None, timeout: float | None = None,
        effort: str | None = None,
    ) -> ChatCompletion:
        """Create one OpenAI-shaped completion through Anthropic's Messages API."""
        with self._lock:
            now = _now()
            rounds = {key: blocks for key, (created, blocks) in self._rounds.items()
                      if now - created < THINKING_TTL}
        system, translated = translate_messages(messages, rounds)
        arguments = {"model": model, "max_tokens": MAX_TOKENS, "messages": translated}
        if system:
            arguments["system"] = system
        if tools:
            arguments["tools"] = [_tool(tool) for tool in tools]
            if tool_choice is not None:
                arguments["tool_choice"] = _tool_choice(tool_choice)
        if timeout is not None:
            arguments["timeout"] = timeout
        if effort is not None:
            arguments["output_config"] = {"effort": effort}
        choice = arguments.get("tool_choice", {})
        forced = choice.get("type") in {"any", "tool"}
        fallback = False
        if forced and self.retry_forced_choice:
            with self._lock:
                fallback = model in self._auto_only
            if fallback:
                logger.warning(f"anthropic: {model} takes no forced tool choice, sent with auto")
            else:
                try:
                    reply = self._client.messages.create(**arguments)
                except anthropic.BadRequestError as error:
                    if not _refuses_forced_choice(error):
                        raise
                    with self._lock:
                        self._auto_only.add(model)
                    logger.warning(f"anthropic: {model} refused a forced tool choice, retried with auto ({error.body})")
                    fallback = True
            if fallback:
                arguments["tool_choice"] = {"type": "auto"}
                reply = self._client.messages.create(**arguments)
        else:
            reply = self._client.messages.create(**arguments)
        completion = to_completion(reply)
        calls = completion.choices[0].message.tool_calls
        if calls:
            saved = _saved_blocks(reply)
            with self._lock:
                now = _now()
                self._rounds = {key: entry for key, entry in self._rounds.items()
                                if now - entry[0] < THINKING_TTL}
                self._rounds[calls[0].id] = (now, saved)
        return completion


def translate_messages(messages: list[dict], rounds: dict[str, list[dict]] | None = None) -> tuple[list[dict], list[dict]]:
    """Translate a plain system and conversation into Anthropic message blocks."""
    has_system = bool(messages and messages[0]["role"] == "system")
    system = system_blocks(messages[0]["content"]) if has_system else []
    turns = messages[1:] if has_system else messages
    translated = []
    for message in turns:
        item = _message(message, rounds or {}, translated)
        if item is not None:
            translated.append(item)
    return system, translated


def system_blocks(text: str) -> list[dict]:
    """Split stable instructions from the changing context and mark the stable text for caching."""
    if not text.strip():
        return []
    index = text.rfind(CONTEXT_HEADING)
    if index == -1:
        return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]
    stable = text[:index].rstrip()
    if not stable:
        return [{"type": "text", "text": text}]
    return [
        {"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": text[index:]},
    ]


def to_completion(message: Message) -> ChatCompletion:
    """Normalize a Messages API reply to the OpenAI completion shape."""
    text, uses = [], []
    for block in message.content:
        kind = getattr(block, "type", None)
        if kind == "text":
            text.append(block.text)
        elif kind == "tool_use":
            uses.append(block)
    text = "".join(text)
    cut = message.stop_reason in {"max_tokens", "model_context_window_exceeded"} and bool(uses)
    calls = [{"id": block.id, "type": "function", "function": {
            "name": block.name, "arguments": json.dumps(block.input, ensure_ascii=False),
        }} for block in uses] if message.stop_reason == "tool_use" else []
    content = None if message.stop_reason == "refusal" or cut else text
    assistant = {"role": "assistant", "content": content}
    if calls:
        assistant["tool_calls"] = calls
    usage = message.usage
    cached = usage.cache_read_input_tokens or 0
    prompt = usage.input_tokens + cached + (usage.cache_creation_input_tokens or 0)
    completion = usage.output_tokens
    return ChatCompletion.model_validate({
        "id": message.id,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": message.model,
        "choices": [{
            "index": 0,
            "message": assistant,
            "finish_reason": _FINISH.get(message.stop_reason, "stop"),
        }],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "prompt_tokens_details": {"cached_tokens": cached},
        },
    })


def _message(message: dict, rounds: dict[str, list[dict]], translated: list[dict]) -> dict | None:
    role, content = message["role"], message.get("content", "")
    if role == "user":
        content = _content(content)
        if not content:
            return None
        return {"role": "user", "content": content}
    if role == "tool":
        _append_user(translated, [{"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": content}])
        return None
    if role == "system":
        if isinstance(content, str) and content.strip():
            _append_user(translated, [{"type": "text", "text": content}])
        return None
    if role == "assistant" and message.get("tool_calls"):
        calls = [call if isinstance(call, ChatCompletionMessageFunctionToolCall)
                 else ChatCompletionMessageFunctionToolCall.model_validate(call) for call in message["tool_calls"]]
        if calls[0].id in rounds:
            content = rounds[calls[0].id]
        else:
            content = [{"type": "text", "text": content}] if isinstance(content, str) and content.strip() else []
            for call in calls:
                try:
                    arguments = json.loads(call.function.arguments or "{}")
                except (json.JSONDecodeError, TypeError):
                    raise ValueError(f"tool call {call.id} has arguments that are not a JSON object")
                if not isinstance(arguments, dict):
                    raise ValueError(f"tool call {call.id} has arguments that are not a JSON object")
                content.append({"type": "tool_use", "id": call.id, "name": call.function.name, "input": arguments})
        return {"role": "assistant", "content": content}
    if role == "assistant":
        if isinstance(content, str) and not content.strip():
            return None
        return {"role": "assistant", "content": content}
    raise ValueError(f"a {role} message is not translated for Claude yet")


def _append_user(messages: list[dict], blocks: list[dict]) -> None:
    if messages and messages[-1]["role"] == "user":
        content = messages[-1]["content"]
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
            messages[-1]["content"] = content
        content.extend(blocks)
    else:
        messages.append({"role": "user", "content": blocks})


def _tool(tool: dict) -> dict:
    function = tool["function"]
    translated = {"name": function["name"],
                  "input_schema": function.get("parameters", {"type": "object", "properties": {}})}
    if "description" in function:
        translated["description"] = function["description"]
    return translated


def _tool_choice(choice: str | dict) -> dict:
    if isinstance(choice, str):
        if choice in {"auto", "none"}:
            return {"type": choice}
        if choice == "required":
            return {"type": "any"}
    if isinstance(choice, dict):
        function = choice.get("function")
        if choice.get("type") == "function" and isinstance(function, dict) and "name" in function:
            return {"type": "tool", "name": function["name"]}
    raise ValueError(f"tool_choice {choice!r} is not translated for Claude")


def _saved_blocks(message: Message) -> list[dict]:
    fields = {"thinking": ("thinking", "signature"), "redacted_thinking": ("data",),
              "text": ("text",), "tool_use": ("id", "name", "input")}
    saved = []
    for block in message.content:
        kind = getattr(block, "type", None)
        if kind in fields:
            saved.append({"type": kind, **{field: getattr(block, field) for field in fields[kind]}})
    return saved


def _content(content: str | list[dict]) -> str | list[dict]:
    if isinstance(content, str):
        return content if content.strip() else ""
    blocks = []
    for part in content:
        if part["type"] == "text":
            if part["text"].strip():
                blocks.append({"type": "text", "text": part["text"]})
        elif part["type"] == "image_url":
            blocks.append(_image(part["image_url"]["url"]))
        else:
            raise ValueError(f"a {part['type']} content part is not translated for Claude yet")
    return blocks


def _image(url: str) -> dict:
    if not url.startswith("data:") or ";base64," not in url:
        raise ValueError("only data URLs are sent to Claude")
    media_type, data = url[5:].split(";base64,", 1)
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}
