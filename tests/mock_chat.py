import json

import httpx
from openai import OpenAI

PREFERENCES = {"data_collection": "deny", "quantizations": ["fp8", "fp16", "bf16", "fp32", "unknown"], "sort": "price"}


def completion(tool: bool = False) -> dict:
    """A minimal valid chat completion, answering a call to `web_search` when `tool` is set."""
    message = {"role": "assistant", "content": "hello"}
    if tool:
        message = {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}]}
    return {"id": "x", "object": "chat.completion", "created": 0, "model": "m", "usage": {"cost": 0.0, "prompt_tokens": 1,
            "completion_tokens": 1, "total_tokens": 2}, "choices": [{"index": 0, "message": message,
            "finish_reason": "tool_calls" if tool else "stop"}]}


def anthropic_message(text: str = "hola", stop_reason: str = "end_turn", content: list | None = None,
                      usage: dict | None = None) -> dict:
    """A minimal valid Messages API reply; `content=[]` stays empty."""
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": content if content is not None else [{"type": "text", "text": text}],
            "stop_reason": stop_reason, "stop_sequence": None,
            "usage": usage or {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0,
                               "cache_creation_input_tokens": 0}}


def recorder(requests: list, tool: bool = False, failing_host: str | None = None,
             anthropic_reply: tuple | list | None = None, headers: list | None = None):
    """A handler that records each request as (host, body) and answers 500 for `failing_host`, a (status, json)
    for api.anthropic.com, else a completion; each request's headers are appended to `headers` when given.
    A list of (status, json) is answered in order, the last one repeating."""
    replies = anthropic_reply if isinstance(anthropic_reply, list) else [anthropic_reply or (200, anthropic_message())]
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.host, json.loads(request.content)))
        if headers is not None:
            headers.append(dict(request.headers))
        if request.url.host == failing_host:
            return httpx.Response(500, json={"error": "down"})
        if request.url.host == "api.anthropic.com":
            asked.append(request)
            status, body = replies[min(len(asked), len(replies)) - 1]
            return httpx.Response(status, json=body)
        return httpx.Response(200, json=completion(tool))
    return handler


def client_for(base_url: str, handler) -> OpenAI:
    """A real client whose transport is the handler: the request still crosses the SDK."""
    return OpenAI(base_url=base_url, api_key="test-key", max_retries=0,
                  http_client=httpx.Client(transport=httpx.MockTransport(handler)))
