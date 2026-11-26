"""Putting Rukh online: the hosting address, the start script and the deployment files."""

from __future__ import annotations

from pathlib import Path

import pytest

from rukh.services import account
from rukh.ui import middleware

ROOT = Path(__file__).resolve().parents[1]


def test_the_hosting_address_is_allowed_only_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('RENDER_EXTERNAL_HOSTNAME', raising=False)
    assert middleware.hosting_address() == ''
    assert not middleware.host_allowed('rukh-abc1.onrender.com')
    monkeypatch.setenv('RENDER_EXTERNAL_HOSTNAME', ' Rukh-ABC1.onrender.com ')
    assert middleware.hosting_address() == 'rukh-abc1.onrender.com'
    assert middleware.host_allowed('rukh-abc1.onrender.com')
    assert middleware.host_allowed('rukh-abc1.onrender.com:443')
    # Only the one address the host gives this app, not every app on the same hosting service.
    assert not middleware.host_allowed('someone-else.onrender.com')
    assert not middleware.host_allowed('rukh-abc1.onrender.com.attacker.example')


def test_a_chosen_demo_password_is_never_printed_or_written_down(capsys: pytest.CaptureFixture[str],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.cli import main
    from rukh.config import reset_settings
    from rukh.services import auth

    monkeypatch.setenv('RUKH_DEMO_PASSWORD', 'supervisor-demo-1')
    reset_settings()
    assert main(['seed', '--demo']) == 0
    out = capsys.readouterr().out
    assert 'supervisor-demo-1' not in out and 'the password you set' in out
    details = (account.get_settings().ensure_data_dir() / account.DEMO_DETAILS_FILE).read_text(encoding='utf-8')
    assert 'supervisor-demo-1' not in details and 'RUKH_DEMO_PASSWORD' in details
    assert auth.authenticate(account.DEMO_EMAIL, 'supervisor-demo-1').email == account.DEMO_EMAIL


def test_the_deployment_files_keep_secrets_out() -> None:
    blueprint = (ROOT / 'render.yaml').read_text(encoding='utf-8')
    assert 'plan: free' in blueprint and 'runtime: docker' in blueprint
    for name in ('RUKH_DEMO_PASSWORD', 'RUKH_ADMIN_PASSWORD', 'RUKH_GROQ_API_KEY', 'RUKH_GEMINI_API_KEY'):
        block = blueprint.split(f'key: {name}', 1)[1].split('- key:', 1)[0]
        assert 'sync: false' in block and 'value:' not in block, name  # typed into the hosting dashboard only
    ignored = (ROOT / '.dockerignore').read_text(encoding='utf-8').split()
    for private in ('.env', 'var', '.git', '.venv'):
        assert private in ignored, private
    dockerfile = (ROOT / 'Dockerfile').read_text(encoding='utf-8')
    assert 'USER rukh' in dockerfile and 'uv sync --locked --no-dev' in dockerfile
    script = (ROOT / 'scripts' / 'start-server.sh').read_text(encoding='utf-8')
    assert 'echo' not in script and 'set -x' not in script  # nothing that prints a password into the logs
    assert '--host 0.0.0.0 --port "${PORT:-8080}"' in script


def test_a_short_demo_password_stops_with_a_clear_message(capsys: pytest.CaptureFixture[str],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.cli import main
    from rukh.config import reset_settings

    monkeypatch.setenv('RUKH_DEMO_PASSWORD', 'short')
    reset_settings()
    assert main(['seed', '--demo']) == 1
    captured = capsys.readouterr()
    assert 'The demo password was not accepted: Use at least 10 characters' in captured.err
    assert 'short' not in captured.out
