import importlib
import json
import os

import pytest

import config

ROLES = ("general", "code", "memory", "vision", "router")
FIXTURE = {
    "general": [("anthropic", "claude-sonnet-5-5"), ("deepseek", "deepseek-chat"), ("openrouter", "tencent/hy4-flash"),
                ("openrouter", "z-ai/glm-5.3")],
    "code": [("openrouter", "openai/gpt-6-luna"), ("openrouter", "deepseek/deepseek-v4.1-flash-1017"), ("openrouter", "z-ai/glm-5.3"), ("deepseek", "deepseek-chat")],
    "memory": [("deepseek", "deepseek-chat"), ("openrouter", "thinkingmachines/inkling-2-small"), ("openrouter", "openai/gpt-6-luna")],
    "vision": [("openrouter", "openai/gpt-6-luna"), ("openrouter", "z-ai/glm-5.3-flash")],
    "router": [("decisions", "typesafe/jev-1.13"), ("anthropic", "claude-sonnet-5-5"), ("deepseek", "deepseek-chat")],
}
IDS = ["claude-sonnet-5-5", "deepseek-chat", "openai/gpt-oss-120b", "z-ai/glm-5.2", "openai/gpt-5-nano", "z-ai/glm-5.3-flash",
       "bytedance-seed/seed-1.6-flash", "openai/gpt-oss-20b", "gemini-3.5-flash-lite", "whisper-large-v3-turbo",
       "tencent/hy4-flash", "z-ai/glm-5.3", "deepseek/deepseek-v4.1-flash-1017", "openai/gpt-6-luna", "thinkingmachines/inkling-2-small", "baai/bge-m3"]


@pytest.fixture
def started():
    yield importlib.reload(config)
    importlib.reload(config)


def test_started_tabris_calls_the_same_models_in_the_same_order(started):
    assert started.MODELS_PATH == os.path.join(os.path.dirname(started.__file__), "models.toml")
    assert set(started.AGENT_ROLES) == set(FIXTURE)
    for role, chain in FIXTURE.items():
        expected = [{"provider": p, "model": m} for p, m in chain]
        if role == "general":
            expected[0]["effort"] = "medium"
        if role == "router":
            expected[1]["effort"] = "low"
        assert started.AGENT_ROLES[role]["providers"] == expected
    assert started.TRANSCRIBE_PROVIDERS == ["groq"]
    assert started.TRANSCRIBE_MODEL == "whisper-large-v3-turbo"
    assert started.EMBED_MODEL == "baai/bge-m3"
    assert started.AGENT_ROLES["general"]["temperature"] == 0.7
    assert started.AGENT_ROLES["router"]["temperature"] == 0.0
    assert started.AGENT_ROLES["vision"]["timeout"] == 40
    assert started.AGENT_ROLES["general"].get("timeout", started.PROVIDER_TIMEOUT) >= 9


def test_config_holds_no_model_id_any_more():
    with open(config.__file__, encoding="utf-8") as f:
        text = f.read()
    assert [i for i in IDS if i in text] == []
    assert '"providers": [' not in text


def valid_file(**changes):
    """A valid models file from the fixture's prefixed ids, with each named table replaced or, given None, dropped."""
    tables = {role: json.dumps(["%s:%s" % link if link[0] != "openrouter" else link[1] for link in chain])
              for role, chain in FIXTURE.items()}
    tables["transcribe"] = '["groq:whisper-large-v3-turbo"]'
    tables["embed"] = '["baai/bge-m3"]'
    bodies = {name: f"models = {models}" for name, models in tables.items()}
    for name, body in changes.items():
        bodies.pop(name, None) if body is None else bodies.__setitem__(name, body)
    return "\n".join(f"[{name}]\n{body}\n" for name, body in bodies.items())


CLAUDE = 'models = ["anthropic:claude-sonnet-5-5"]'
BAD_EFFORT = "'general' effort must map model ids to effort names"
NON_EMPTY = "must hold only a non-empty list 'models' of model ids"


@pytest.mark.parametrize("text, tail, exact", [
    (None, "cannot be read (", False),
    ("general = [", "does not parse (", False),
    (valid_file(router=None), "no table for 'router'", True),
    (valid_file(chat='models = ["openai/gpt-oss-120b"]'), "unknown table 'chat'", True),
    (valid_file(code="models = []"), f"'code' {NON_EMPTY}", True),
    (valid_file(memory='models = ["deepseek:deepseek-chat", 3]'), f"'memory' {NON_EMPTY}", True),
    (valid_file(vision='models = ["openai/gpt-5-nano"]\ntemperature = 0.7'), f"'vision' {NON_EMPTY}", True),
    (valid_file(general='models = ["openai:gpt-5"]'), "'openai:gpt-5' names no known provider", True),
    (valid_file(general='models = ["decisions:typesafe/jev-1.13", "deepseek:deepseek-chat"]'),
     "'general' cannot hold a decision model, only 'router' can", True),
    (valid_file(router='models = ["decisions:typesafe/jev-1.13"]'), "'router' must also hold a model that writes", True),
    (valid_file(general='models = ["deepseek:"]'), "'deepseek:' names no known provider", True),
    (valid_file(transcribe='models = ["whisper-large-v3-turbo"]'),
     "'whisper-large-v3-turbo' names no transcription provider", True),
    (valid_file(transcribe='models = ["groq:whisper-large-v3-turbo", "groq:whisper-large-v3"]'),
     "'transcribe' models must share one model id", True),
    (valid_file(embed=None), "no table for 'embed'", True),
    (valid_file(embed='models = ["baai/bge-m3", "intfloat/multilingual-e5-large"]'),
     "'embed' must hold one model reached through OpenRouter", True),
    (valid_file(embed='models = ["deepseek:deepseek-chat"]'),
     "'embed' must hold one model reached through OpenRouter", True),
    (valid_file(general=f'{CLAUDE}\neffort = "medium"'), BAD_EFFORT, True),
    (valid_file(general=f'{CLAUDE}\neffort = {{ "anthropic:claude-sonnet-5-5" = 3 }}'), BAD_EFFORT, True),
    (valid_file(general=f'{CLAUDE}\neffort = {{}}'), BAD_EFFORT, True),
    (valid_file(general=f'{CLAUDE}\neffort = {{ "anthropic:claude-haiku-5-5" = "medium" }}'),
     "'general' effort names 'anthropic:claude-haiku-5-5', which is not one of its models", True),
    (valid_file(general='models = ["deepseek:deepseek-chat"]\neffort = { "deepseek:deepseek-chat" = "medium" }'),
     "'deepseek:deepseek-chat' names no provider that takes an effort", True),
    (valid_file(general=f'{CLAUDE}\neffort = {{ "anthropic:claude-sonnet-5-5" = "medium-ish" }}'),
     "'medium-ish' is not an effort: low, medium, high, xhigh, max", True),
])
def test_a_models_file_that_does_not_give_every_role_its_models_stops_the_start(tmp_path, text, tail, exact):
    path = str(tmp_path / "models.toml")
    if text is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    with pytest.raises(config.ModelsFileError) as error:
        config.read_models(path, ROLES)
    message = str(error.value)
    assert (message == f"{path}: {tail}") if exact else message.startswith(f"{path}: {tail}")


def test_an_effort_beside_a_roles_models_rides_on_that_link_only(tmp_path):
    path = str(tmp_path / "models.toml")
    with open(path, "w", encoding="utf-8") as f:
        f.write(valid_file(general='models = ["anthropic:claude-sonnet-5-5", "deepseek:deepseek-chat"]\n'
                                   'effort = { "anthropic:claude-sonnet-5-5" = "medium" }'))
    tables = config.read_models(path, ROLES)
    assert tables["general"] == [{"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium"},
                                 {"provider": "deepseek", "model": "deepseek-chat"}]
    assert [link for role, links in tables.items() if role != "general" for link in links if "effort" in link] == []
