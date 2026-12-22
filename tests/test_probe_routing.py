import config
import httpx
import pytest
from unittest.mock import patch

from core import decisions, providers
from tools import probe_routing

WRITER = {"provider": "deepseek", "model": "writer"}
DECIDER = {"provider": "decisions", "model": "vendor/decider"}


def test_the_lot_holds_every_role_a_message_can_get():
    assert {expected for expected, _ in probe_routing.CASES} == {"general", "code", "exit"}


def test_a_failed_call_is_an_error_never_a_hit_on_general():
    with patch("core.providers._call_provider", side_effect=RuntimeError("down")), pytest.raises(RuntimeError, match="down"):
        probe_routing.ask(WRITER, "hola")


def test_only_the_model_under_measurement_is_asked_and_the_list_comes_back(monkeypatch):
    monkeypatch.setattr(providers, "ROLES", config.AGENT_ROLES)   # another test reloads config, leaving two copies
    before = config.AGENT_ROLES["router"]["providers"]
    with patch("core.providers._call_provider", return_value=providers.ChatResponse("code")) as call:
        assert probe_routing.ask(WRITER, "Fix this bug")[1] == "code"
    assert [c.args[:2] for c in call.call_args_list] == [("deepseek", "writer")]
    assert config.AGENT_ROLES["router"]["providers"] is before


@pytest.mark.real_decisions
@pytest.mark.parametrize("answer", [{"type": "refusal"}, {"type": "choice", "choice": "memory"}])
def test_a_decision_production_throws_away_is_an_error_never_a_hit_on_general(monkeypatch, answer):
    monkeypatch.setattr(providers, "ROLES", config.AGENT_ROLES)
    reply = httpx.Response(200, json={"answers": {"decision": answer}}, request=httpx.Request("POST", decisions.URL))
    with patch("core.decisions.deadline.post", return_value=reply), pytest.raises(RuntimeError):
        probe_routing.ask(DECIDER, "hola")


def test_a_written_word_that_is_no_role_is_an_error_never_a_hit_on_general(monkeypatch):
    monkeypatch.setattr(providers, "ROLES", config.AGENT_ROLES)
    with patch("core.providers._call_provider", return_value=providers.ChatResponse("I think it is code")), \
            pytest.raises(ValueError):
        probe_routing.ask(WRITER, "hola")


def test_a_model_of_the_list_is_measured_at_the_effort_production_asks():
    asked = []
    with patch("tools.probe_routing.ask", side_effect=lambda link, text: asked.append(link) or (0.1, "general")):
        for link in config.AGENT_ROLES["router"]["providers"]:
            probe_routing.main([f"{link['provider']}:{link['model']}", "--rounds", "1"])
    assert [link for i, link in enumerate(asked) if i % len(probe_routing.CASES) == 0] == config.AGENT_ROLES["router"]["providers"]
