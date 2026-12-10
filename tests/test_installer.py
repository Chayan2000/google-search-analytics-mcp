import json
import sys
from unittest.mock import MagicMock

import pytest

from google_search_analytics_mcp.installer import (
    SetupError,
    build_server_config,
    install_claude_config,
    install_codex,
    install_hermes,
)
from google_search_analytics_mcp.installer import (
    main as installer_main,
)


def test_server_config_is_reusable_stdio_entry(tmp_path):
    client_file = tmp_path / "client_secret.json"
    client_file.touch()

    result = build_server_config(client_file, executable="python-test")

    assert result == {
        "command": "python-test",
        "args": ["-m", "google_search_analytics_mcp.server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": str(client_file.resolve())},
    }


def test_claude_config_install_preserves_other_servers(tmp_path):
    config_path = tmp_path / "claude_desktop_config.json"
    config_path.write_text(
        json.dumps({"mcpServers": {"other": {"command": "other-server"}}}),
        encoding="utf-8",
    )
    client_file = tmp_path / "client_secret.json"
    client_file.touch()
    expected_server = build_server_config(client_file, executable="python-test")

    install_claude_config(config_path, expected_server)

    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["mcpServers"]["other"] == {"command": "other-server"}
    assert saved["mcpServers"]["google-search-analytics"] == expected_server


def test_claude_install_refuses_to_replace_conflicting_server(tmp_path):
    config_path = tmp_path / "claude_desktop_config.json"
    config_path.write_text(
        json.dumps({"mcpServers": {"google-search-analytics": {"command": "custom"}}}),
        encoding="utf-8",
    )
    client_file = tmp_path / "client_secret.json"
    client_file.touch()
    server = build_server_config(client_file, executable="python-test")

    with pytest.raises(SetupError, match="already has a different"):
        install_claude_config(config_path, server)

    assert json.loads(config_path.read_text(encoding="utf-8"))["mcpServers"][
        "google-search-analytics"
    ]["command"] == "custom"


def test_hermes_install_uses_native_mcp_cli():
    run = MagicMock(
        side_effect=[
            MagicMock(
                returncode=1,
                stdout="Config key not set: mcp_servers.google-search-analytics",
                stderr="",
            ),
            MagicMock(returncode=0, stdout="Added", stderr=""),
        ]
    )
    server = {
        "command": "python-test",
        "args": ["-m", "google_search_analytics_mcp.server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": "C:/private/client.json"},
    }

    install_hermes(server, executable="hermes", runner=run)

    args = run.call_args_list[-1].args[0]
    assert args[:4] == ["hermes", "mcp", "add", "google-search-analytics"]
    assert "--command" in args and "python-test" in args
    assert "--env" in args and "GOOGLE_OAUTH_CLIENT_FILE=C:/private/client.json" in args
    assert args[-3:] == ["--args", "-m", "google_search_analytics_mcp.server"]
    assert run.call_args_list[-1].kwargs == {
        "check": False,
        "input": "y\n",
        "capture_output": True,
        "text": True,
    }


def test_hermes_install_is_idempotent_when_server_is_present():
    server = {
        "command": r"C:\Program Files\Python\python.exe",
        "args": ["-m", "server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": r"C:\private\client.json"},
    }
    existing = {
        **server,
        "command": "C:/Program Files/Python/python.exe",
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": "C:/private/client.json"},
    }
    run = MagicMock(
        return_value=MagicMock(returncode=0, stdout=json.dumps(existing), stderr="")
    )

    result = install_hermes(server, executable="hermes", runner=run)

    assert result == "already configured"
    run.assert_called_once_with(
        ["hermes", "config", "get", "--json", "mcp_servers.google-search-analytics"],
        check=False,
        capture_output=True,
        text=True,
    )


def test_hermes_install_reports_disabled_existing_entry():
    server = {"command": "python", "args": ["-m", "server"], "env": {}}
    existing = {**server, "enabled": False}
    run = MagicMock(
        return_value=MagicMock(returncode=0, stdout=json.dumps(existing), stderr="")
    )

    with pytest.raises(SetupError, match="disabled"):
        install_hermes(server, executable="hermes", runner=run)


def test_hermes_install_refuses_to_skip_mismatched_entry():
    run = MagicMock(
        return_value=MagicMock(
            returncode=0,
            stdout=json.dumps({"command": "different-server", "args": [], "env": {}}),
            stderr="",
        )
    )
    server = {"command": "python", "args": ["-m", "server"], "env": {}}

    with pytest.raises(SetupError, match="different"):
        install_hermes(server, executable="hermes", runner=run)

    run.assert_called_once()



def test_hermes_install_fails_closed_on_unexpected_lookup_error():
    run = MagicMock(
        return_value=MagicMock(returncode=2, stdout="", stderr="unsupported option")
    )
    server = {"command": "python", "args": ["-m", "server"], "env": {}}

    with pytest.raises(SetupError, match="Could not inspect"):
        install_hermes(server, executable="hermes", runner=run)

    run.assert_called_once()


def test_hermes_install_rejects_extra_existing_env():
    server = {
        "command": "python",
        "args": ["-m", "server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": "C:/private/client.json"},
    }
    existing = {**server, "env": {**server["env"], "UNEXPECTED_SETTING": "value"}}
    run = MagicMock(
        return_value=MagicMock(returncode=0, stdout=json.dumps(existing), stderr="")
    )

    with pytest.raises(SetupError, match="different"):
        install_hermes(server, executable="hermes", runner=run)



def test_codex_install_is_idempotent_when_server_is_present():
    server = {
        "command": "python",
        "args": ["-m", "server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": "C:/private/client.json"},
    }
    run = MagicMock(
        return_value=MagicMock(returncode=0, stdout=json.dumps(server), stderr="")
    )

    result = install_codex(server, executable="codex", runner=run)

    assert result == "already configured"
    run.assert_called_once_with(
        ["codex", "mcp", "get", "google-search-analytics", "--json"],
        check=False,
        capture_output=True,
        text=True,
    )


def test_codex_install_uses_native_mcp_cli():
    run = MagicMock(
        side_effect=[
            MagicMock(
                returncode=1,
                stdout="No MCP server named 'google-search-analytics' found.",
                stderr="",
            ),
            MagicMock(returncode=0, stdout="Added", stderr=""),
        ]
    )
    server = {
        "command": sys.executable,
        "args": ["-m", "google_search_analytics_mcp.server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": "C:/private/client.json"},
    }

    install_codex(server, executable="codex", runner=run)

    args = run.call_args_list[-1].args[0]
    assert args[:4] == ["codex", "mcp", "add", "google-search-analytics"]
    assert "--env" in args and "GOOGLE_OAUTH_CLIENT_FILE=C:/private/client.json" in args
    assert args[-4:] == ["--", sys.executable, "-m", "google_search_analytics_mcp.server"]


def test_codex_install_fails_closed_on_unexpected_lookup_error():
    run = MagicMock(
        return_value=MagicMock(returncode=2, stdout="usage error", stderr="unsupported option")
    )
    server = {"command": "python", "args": ["-m", "server"], "env": {}}

    with pytest.raises(SetupError, match="Could not inspect"):
        install_codex(server, executable="codex", runner=run)

    run.assert_called_once()


def test_codex_install_rejects_extra_existing_env():
    server = {
        "command": "python",
        "args": ["-m", "server"],
        "env": {"GOOGLE_OAUTH_CLIENT_FILE": "C:/private/client.json"},
    }
    existing = {**server, "env": {**server["env"], "UNEXPECTED_SETTING": "value"}}
    run = MagicMock(
        return_value=MagicMock(returncode=0, stdout=json.dumps(existing), stderr="")
    )

    with pytest.raises(SetupError, match="different"):
        install_codex(server, executable="codex", runner=run)


def test_setup_command_reports_missing_oauth_file_without_traceback(tmp_path, capsys):
    missing = tmp_path / "missing-client.json"

    with pytest.raises(SystemExit) as exit_info:
        installer_main(
            ["setup", "--client", "claude", "--oauth-client-file", str(missing)]
        )

    assert exit_info.value.code == 1
    output = capsys.readouterr().out
    assert "OAuth client JSON file not found" in output
    assert "Traceback" not in output


def test_setup_command_installs_claude_config(tmp_path, monkeypatch, capsys):
    client_file = tmp_path / "client_secret.json"
    client_file.touch()
    monkeypatch.setenv("APPDATA", str(tmp_path))

    installer_main(
        ["setup", "--client", "claude", "--oauth-client-file", str(client_file)]
    )

    config_path = tmp_path / "Claude" / "claude_desktop_config.json"
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["mcpServers"]["google-search-analytics"]["command"] == sys.executable
    assert "claude: configured" in capsys.readouterr().out



