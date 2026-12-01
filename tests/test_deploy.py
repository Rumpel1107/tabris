import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def fake(tmp_path, name, body):
    """Write a fake command into <tmp>/bin."""
    path = tmp_path / "bin" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("#!/usr/bin/env bash\n" + body + "\n")
    path.chmod(0o755)


def run_script(tmp_path, script, args, **env):
    """Run a tools/ script with a clean environment and the fakes first in PATH."""
    full_env = {"PATH": f"{tmp_path}/bin:" + os.environ["PATH"], "HOME": str(tmp_path), **env}
    done = subprocess.run(
        ["bash", str(REPO / "tools" / script), *args],
        env=full_env, capture_output=True, text=True,
    )
    return done.returncode, done.stdout + done.stderr


def run_deploy(tmp_path, keys, current, uid):
    """Run deploy.sh as `uid` on a machine called `current`, keys file lines given (None: no file)."""
    fake(tmp_path, "hostname", f"echo {current}")
    fake(tmp_path, "id", f"echo {uid}")
    fake(tmp_path, "sudo", f"touch {tmp_path}/reached\nexit 1")
    if keys is not None:
        deploy_dir = tmp_path / "opt"
        deploy_dir.mkdir()
        lines = [*keys, "DISCORD_BOT_TOKEN=token-not-to-print",
                 f"$(touch {tmp_path}/executed)", f"touch {tmp_path}/executed"]
        (deploy_dir / "tabris.env").write_text("\n".join(lines) + "\n")
    return run_script(tmp_path, "deploy.sh", ["v0.2.0"], TABRIS_DEPLOY_DIR=str(tmp_path / "opt"))


def test_deploy_passes_guard_on_machine_the_keys_file_names(tmp_path):
    run_deploy(tmp_path, ["TABRIS_PRODUCTION_HOST=bench-a"], "bench-a", 0)
    assert (tmp_path / "reached").exists()
    assert not (tmp_path / "executed").exists()


@pytest.mark.parametrize("keys, current, uid, message", [
    ([], "bench-b", 0, "TABRIS_PRODUCTION_HOST is empty or missing"),
    (["TABRIS_PRODUCTION_HOST="], "bench-b", 0, "TABRIS_PRODUCTION_HOST is empty or missing"),
    (["TABRIS_PRODUCTION_HOST=bench-a"], "bench-b", 0,
     "this machine is not the one TABRIS_PRODUCTION_HOST names"),
    (["TABRIS_PRODUCTION_HOST=bench-b", "TABRIS_PRODUCTION_HOST=bench-a"], "bench-b", 0,
     "this machine is not the one TABRIS_PRODUCTION_HOST names"),
    (None, "bench-b", 1000, "no keys file at"),
    (["TABRIS_PRODUCTION_HOST=bench-a"], "bench-a", 1000, "run this with sudo"),
])
def test_deploy_refuses_before_the_service_user_is_reached(tmp_path, keys, current, uid, message):
    code, output = run_deploy(tmp_path, keys, current, uid)
    assert code == 2
    assert message in output
    assert not (tmp_path / "reached").exists()
    assert not (tmp_path / "executed").exists()
    for secret in ("bench-a", "bench-b", "token-not-to-print"):
        assert secret not in output
    if keys is None:
        assert "restarting the service needs root" not in output


def test_env_example_declares_production_host_under_a_comment():
    lines = (REPO / ".env.example").read_text().splitlines()
    assert "TABRIS_PRODUCTION_HOST=" in lines
    assert lines[lines.index("TABRIS_PRODUCTION_HOST=") - 1].startswith("#")
