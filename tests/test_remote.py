import pytest

from tests.test_deploy import fake, run_script


def run_remote(tmp_path, args, **env):
    """Run remote.sh with a fake ssh that records its arguments, one per line."""
    fake(tmp_path, "ssh", f'printf "%s\\n" "$@" > {tmp_path}/ssh-args')
    return run_script(tmp_path, "remote.sh", args, **env)


def test_remote_runs_installed_script_over_ssh_with_a_terminal(tmp_path):
    code, _ = run_remote(tmp_path, ["v0.2.0"], TABRIS_DEPLOY_HOST="bench-ssh")
    assert code == 0
    assert (tmp_path / "ssh-args").read_text().splitlines() == [
        "-t", "bench-ssh", "sudo /opt/tabris/deploy.sh v0.2.0"]


@pytest.mark.parametrize("args, env", [
    ([], {}),
    (["v0.2.0", "v0.2.1"], {}),
    (["v0.2.0"], {"TABRIS_DEPLOY_HOST": ""}),
    (["v0.2"], {}),
    (["latest"], {}),
    (["v0.2.0;reboot"], {}),
    (["v0.2.0\nreboot"], {}),
    (["v0.2.0"], {"TABRIS_DEPLOY_DIR": "opt/tabris"}),
    (["v0.2.0"], {"TABRIS_DEPLOY_DIR": "/opt/tab ris"}),
    (["v0.2.0"], {"TABRIS_DEPLOY_DIR": "/opt/tabris\n/tmp"}),
])
def test_remote_refuses_and_never_calls_ssh(tmp_path, args, env):
    env = {"TABRIS_DEPLOY_HOST": "bench-ssh", **env}
    code, output = run_remote(tmp_path, args, **env)
    assert code == 2
    assert output.strip()
    assert not (tmp_path / "ssh-args").exists()
