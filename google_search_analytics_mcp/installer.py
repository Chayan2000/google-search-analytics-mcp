from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

SERVER_NAME = "google-search-analytics"
SERVER_MODULE = "google_search_analytics_mcp.server"
ENV_CLIENT_FILE = "GOOGLE_OAUTH_CLIENT_FILE"
Runner = Callable[..., subprocess.CompletedProcess[str]]


class SetupError(RuntimeError):
    """Raised when a client cannot be configured safely."""


def build_server_config(
    oauth_client_file: str | Path,
    executable: str | None = None,
) -> dict[str, object]:
    """Build a shared stdio MCP entry for supported AI clients."""
    client_file = Path(oauth_client_file).expanduser()
    if not client_file.is_file():
        raise SetupError(f"OAuth client JSON file not found: {client_file}")
    return {
        "command": executable or sys.executable,
        "args": ["-m", SERVER_MODULE],
        "env": {ENV_CLIENT_FILE: str(client_file.resolve())},
    }


def claude_config_path() -> Path:
    """Return Claude Desktop's MCP configuration path for this platform."""
    system = platform.system()
    if system == "Windows":
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise SetupError("APPDATA is not set; cannot locate Claude Desktop config")
        return Path(appdata) / "Claude" / "claude_desktop_config.json"
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def install_claude_config(
    config_path: str | Path,
    server_config: Mapping[str, object],
    *,
    replace: bool = False,
) -> str:
    """Merge our server into Claude's JSON config without disturbing other entries."""
    path = Path(config_path).expanduser()
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SetupError("Claude config is unreadable or invalid JSON; left unchanged") from exc
    else:
        config = {}
    if not isinstance(config, dict):
        raise SetupError("Claude config root must be a JSON object; left unchanged")
    servers = config.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise SetupError("Claude config mcpServers must be an object; left unchanged")
    current = servers.get(SERVER_NAME)
    if current == dict(server_config):
        return "already configured"
    if current is not None and not replace:
        raise SetupError(
            f"Claude already has a different '{SERVER_NAME}' entry; use --replace to back it up and replace it"
        )
    if current is not None:
        backup = path.with_suffix(path.suffix + ".bak")
        if backup.exists():
            raise SetupError(f"Refusing to overwrite existing backup: {backup}")
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    servers[SERVER_NAME] = dict(server_config)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return "configured"


def _normalized_cli_value(key: str, value: object) -> object:
    if key in {"command", ENV_CLIENT_FILE} and isinstance(value, str):
        return os.path.normcase(os.path.normpath(value))
    return value


def _is_missing_cli_entry(client: str, result: subprocess.CompletedProcess[str]) -> bool:
    message = (result.stdout or "").strip() or (result.stderr or "").strip()
    if client == "hermes":
        return message == f"Config key not set: mcp_servers.{SERVER_NAME}"
    return re.fullmatch(
        rf"(?:Error:\s*)?No MCP server named '{re.escape(SERVER_NAME)}' found\.?",
        message,
    ) is not None


def _check_existing_cli_entry(
    client: str,
    executable: str,
    expected: Mapping[str, object],
    runner: Runner,
) -> bool:
    if client == "hermes":
        query = [
            executable,
            "config",
            "get",
            "--json",
            f"mcp_servers.{SERVER_NAME}",
        ]
    else:
        query = [executable, "mcp", "get", SERVER_NAME, "--json"]
    result = runner(query, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        if _is_missing_cli_entry(client, result):
            return False
        raise SetupError(
            f"Could not inspect the existing {client} MCP entry safely; "
            "fix the client CLI/config error and rerun setup"
        )
    try:
        current = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SetupError(f"Could not read the existing {client} MCP entry as JSON") from exc
    if current is None:
        return False
    if not isinstance(current, Mapping):
        raise SetupError(f"The existing {client} MCP entry has an unexpected format")
    if current.get("enabled") is False:
        raise SetupError(f"The existing {client} '{SERVER_NAME}' MCP entry is disabled")
    expected_env = expected.get("env", {})
    current_env = current.get("env", {})
    matches = (
        _normalized_cli_value("command", current.get("command"))
        == _normalized_cli_value("command", expected.get("command"))
        and current.get("args", []) == expected.get("args", [])
        and isinstance(current_env, Mapping)
        and isinstance(expected_env, Mapping)
        and {
            key: _normalized_cli_value(key, value) for key, value in current_env.items()
        }
        == {
            key: _normalized_cli_value(key, value) for key, value in expected_env.items()
        }
    )
    if not matches:
        raise SetupError(
            f"{client.capitalize()} already has a different '{SERVER_NAME}' entry; "
            f"remove it before rerunning setup"
        )
    return True


def install_hermes(
    server_config: Mapping[str, object],
    *,
    executable: str | None = None,
    runner: Runner = subprocess.run,
) -> str:
    """Register the local MCP server through Hermes' supported CLI."""
    cli = executable or shutil.which("hermes")
    if not cli:
        raise SetupError("Hermes CLI not found. Install Hermes, then rerun setup.")
    if _check_existing_cli_entry("hermes", cli, server_config, runner):
        return "already configured"
    env = server_config.get("env", {})
    if not isinstance(env, Mapping):
        raise SetupError("MCP server env must be a key/value mapping")
    command = [cli, "mcp", "add", SERVER_NAME, "--command", str(server_config["command"])]
    for key, value in env.items():
        command.extend(["--env", f"{key}={value}"])
    args = server_config.get("args", [])
    if not isinstance(args, Sequence) or isinstance(args, str):
        raise SetupError("MCP server args must be a list of strings")
    command.extend(["--args", *[str(value) for value in args]])
    result = runner(command, check=False, input="y\n", capture_output=True, text=True)
    if result.returncode != 0:
        raise SetupError("Hermes rejected the MCP entry; inspect `hermes mcp add --help` and retry")
    return "configured"


def install_codex(
    server_config: Mapping[str, object],
    *,
    executable: str | None = None,
    runner: Runner = subprocess.run,
) -> str:
    """Register the local MCP server through Codex's supported CLI."""
    cli = executable or shutil.which("codex")
    if not cli:
        raise SetupError("Codex CLI not found. Install Codex, then rerun setup.")
    if _check_existing_cli_entry("codex", cli, server_config, runner):
        return "already configured"
    env = server_config.get("env", {})
    if not isinstance(env, Mapping):
        raise SetupError("MCP server env must be a key/value mapping")
    command = [cli, "mcp", "add", SERVER_NAME]
    for key, value in env.items():
        command.extend(["--env", f"{key}={value}"])
    args = server_config.get("args", [])
    if not isinstance(args, Sequence) or isinstance(args, str):
        raise SetupError("MCP server args must be a list of strings")
    command.extend(["--", str(server_config["command"]), *[str(value) for value in args]])
    result = runner(command, check=False)
    if result.returncode != 0:
        raise SetupError("Codex rejected the MCP entry; inspect `codex mcp add --help` and retry")
    return "configured"


def install_client(
    client: str,
    server_config: Mapping[str, object],
    *,
    runner: Runner = subprocess.run,
    claude_path: str | Path | None = None,
    replace: bool = False,
) -> str:
    """Install the same MCP server in a supported AI client."""
    name = client.lower()
    if name == "claude":
        return install_claude_config(claude_path or claude_config_path(), server_config, replace=replace)
    if name == "hermes":
        return install_hermes(server_config, runner=runner)
    if name == "codex":
        return install_codex(server_config, runner=runner)
    raise SetupError(f"Unsupported client '{client}'. Choose claude, hermes, codex, or all.")


def main(argv: list[str] | None = None) -> None:
    """Start the stdio MCP server by default, or configure a client with setup."""
    import argparse

    from .google_api import CLIENT_PATH

    parser = argparse.ArgumentParser(prog="google-search-analytics-mcp")
    subparsers = parser.add_subparsers(dest="subcommand")
    setup = subparsers.add_parser("setup", help="configure Claude, Hermes, or Codex")
    setup.add_argument("--client", choices=["claude", "hermes", "codex", "all"], required=True)
    setup.add_argument("--oauth-client-file", type=Path, default=CLIENT_PATH)
    setup.add_argument("--replace", action="store_true", help="back up and replace Claude's existing entry")
    args = parser.parse_args(argv)
    if args.subcommand is None:
        from .server import main as server_main

        server_main()
        return

    client_file = args.oauth_client_file.expanduser()
    try:
        config = build_server_config(client_file)
    except SetupError as exc:
        print(f"setup: {exc}")
        raise SystemExit(1) from exc
    clients = ["claude", "hermes", "codex"] if args.client == "all" else [args.client]
    failures = []
    for client in clients:
        try:
            status = install_client(client, config, replace=args.replace)
        except (OSError, SetupError) as exc:
            failures.append((client, str(exc)))
            print(f"{client}: {exc}")
        else:
            print(f"{client}: {status}")
    if failures:
        raise SystemExit(1)
    print("Restart the selected AI client(s) to load the Google tools.")


if __name__ == "__main__":
    main()
