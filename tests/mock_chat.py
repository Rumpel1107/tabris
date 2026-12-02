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


def recorder(requests: list, tool: bool = False, failing_host: str | None = None):
    """A handler that records each request as (host, body) and answers 500 for `failing_host`, else a completion."""
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.host, json.loads(request.content)))
        if request.url.host == failing_host:
            return httpx.Response(500, json={"error": "down"})
        return httpx.Response(200, json=completion(tool))
    return handler


def client_for(base_url: str, handler) -> OpenAI:
    """A real client whose transport is the handler: the request still crosses the SDK."""
    return OpenAI(base_url=base_url, api_key="test-key", max_retries=0,
                  http_client=httpx.Client(transport=httpx.MockTransport(handler)))
