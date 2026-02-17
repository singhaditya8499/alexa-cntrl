from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from src.errors import ConfigError, NotFoundError


@dataclass(frozen=True)
class AppConfig:
    email: str
    region: str
    device_aliases: Dict[str, str]


def _load_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        values[key] = value
    return values


def _load_aliases(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ConfigError(f"{path} must contain a JSON object")

    aliases: dict[str, str] = {}
    for key, value in parsed.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ConfigError("All alias keys and values in devices.json must be strings")
        aliases[key.strip()] = value.strip()
    return aliases


def load_config(project_root: Optional[Path] = None) -> AppConfig:
    root = project_root or Path.cwd()
    dotenv_values = _load_dotenv(root / ".env")

    email = os.getenv("ALEXA_EMAIL", dotenv_values.get("ALEXA_EMAIL", "")).strip()
    region = os.getenv("ALEXA_REGION", dotenv_values.get("ALEXA_REGION", "us")).strip().lower() or "us"

    if not email:
        raise ConfigError("Missing ALEXA_EMAIL in environment or .env")

    aliases = _load_aliases(root / "config" / "devices.json")
    return AppConfig(email=email, region=region, device_aliases=aliases)


def _looks_like_device_id(token: str) -> bool:
    normalized = token.strip()
    if len(normalized) < 8:
        return False
    if " " in normalized:
        return False
    return any(ch.isdigit() for ch in normalized)


def resolve_device_targets(raw_targets: str, aliases: dict[str, str]) -> list[str]:
    targets = [segment.strip() for segment in raw_targets.split(",") if segment.strip()]
    if not targets:
        raise NotFoundError("No targets supplied. Provide alias or device id in --to.")

    resolved: list[str] = []
    for target in targets:
        if target in aliases:
            resolved.append(aliases[target])
            continue
        if _looks_like_device_id(target):
            resolved.append(target)
            continue
        raise NotFoundError(
            f"Unknown alias '{target}'. Run `alexa devices` or add it to config/devices.json."
        )
    return resolved
