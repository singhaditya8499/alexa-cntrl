from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from src.alexa_client import AlexaClient
from src.auth_store import AuthStore
from src.config import AppConfig, load_config, resolve_device_targets
from src.errors import AlexaControlError


def build_client(project_root: Optional[Path] = None) -> AlexaClient:
    root = project_root or Path.cwd()
    config = load_config(project_root=root)
    auth_store = AuthStore(base_dir=root / ".runtime")
    return AlexaClient(config=config, auth_store=auth_store)


def _render_table(rows: list[list[str]], headers: list[str]) -> str:
    matrix = [headers] + rows
    widths = [max(len(str(matrix[r][c])) for r in range(len(matrix))) for c in range(len(headers))]

    lines = []
    lines.append("  ".join(headers[i].ljust(widths[i]) for i in range(len(headers))))
    lines.append("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        lines.append("  ".join(str(row[i]).ljust(widths[i]) for i in range(len(headers))))
    return "\n".join(lines)


def _print_devices(client: AlexaClient, as_json: bool) -> int:
    devices = client.list_devices()
    payload = [
        {"id": d.device_id, "name": d.name, "type": d.device_type}
        for d in devices
    ]
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        rows = [[d["id"], d["name"], d["type"]] for d in payload]
        print(_render_table(rows, headers=["ID", "Name", "Type"]))
    return 0


def _print_routines(client: AlexaClient, as_json: bool) -> int:
    routines = client.list_routines()
    payload = [{"id": r.routine_id, "name": r.name} for r in routines]
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        rows = [[r["id"], r["name"]] for r in payload]
        print(_render_table(rows, headers=["ID", "Name"]))
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="alexa", description="Control Alexa devices from CLI")
    parser.add_argument("--json", action="store_true", help="Output JSON for list commands")

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("devices", help="List Alexa devices")
    subparsers.add_parser("routines", help="List Alexa routines")

    announce = subparsers.add_parser("announce", help="Send text announcement")
    announce.add_argument("--to", required=True, help="Comma-separated target aliases or device IDs")
    announce.add_argument("--text", required=True, help="Announcement text")

    speak = subparsers.add_parser("speak", help="Send direct TTS speech")
    speak.add_argument("--to", required=True, help="Comma-separated target aliases or device IDs")
    speak.add_argument("--text", required=True, help="Text to speak")

    routine = subparsers.add_parser("routine", help="Trigger routine by id or name")
    routine_group = routine.add_mutually_exclusive_group(required=True)
    routine_group.add_argument("--id", help="Routine id")
    routine_group.add_argument("--name", help="Routine name")

    login = subparsers.add_parser("login", help="Persist Alexa cookie/csrf session")
    login.add_argument("--cookie", required=True, help="Cookie string from authenticated Alexa web session")
    login.add_argument("--csrf", required=True, help="csrf token from authenticated Alexa web session")

    return parser.parse_args(argv)


def run(argv: list[str]) -> int:
    args = parse_args(argv)
    client = build_client()
    try:
        if args.command == "login":
            client.bootstrap_login(cookie=args.cookie, csrf=args.csrf)
            print("Login session saved.")
            return 0

        if args.command == "devices":
            return _print_devices(client, as_json=args.json)

        if args.command == "routines":
            return _print_routines(client, as_json=args.json)

        if args.command == "announce":
            aliases = client.config.device_aliases
            target_ids = resolve_device_targets(args.to, aliases)
            request_id = client.send_announcement(target_ids, args.text)
            print(f"Announcement sent. request_id={request_id}")
            return 0

        if args.command == "speak":
            aliases = client.config.device_aliases
            target_ids = resolve_device_targets(args.to, aliases)
            request_id = client.send_tts(target_ids, args.text)
            print(f"TTS sent. request_id={request_id}")
            return 0

        if args.command == "routine":
            identifier = args.id or args.name
            request_id = client.trigger_routine(identifier)
            print(f"Routine triggered. request_id={request_id}")
            return 0

        return 1
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()


def main() -> None:
    try:
        raise SystemExit(run(sys.argv[1:]))
    except AlexaControlError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":  # pragma: no cover
    main()
