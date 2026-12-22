import config
import pytest
from unittest.mock import patch

from core import providers
from tools import probe_routing

WRITER = {"provider": "deepseek", "model": "writer"}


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
