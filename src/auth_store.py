from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

from src.errors import AuthError


class AuthStore:
    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or (Path.cwd() / ".runtime")
        self.session_path = self.base_dir / "session.json"

    def load_session(self) -> Optional[dict[str, Any]]:
        if not self.session_path.exists():
            return None
        try:
            return json.loads(self.session_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise AuthError("Session file is corrupted. Delete .runtime/session.json and login again.") from exc

    def save_session(self, session_data: dict[str, Any]) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        temp_path = self.session_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(session_data, indent=2), encoding="utf-8")
        temp_path.replace(self.session_path)
        try:
            os.chmod(self.session_path, 0o600)
        except OSError:
            # Best-effort; permission semantics vary on non-POSIX filesystems.
            pass

    def clear_session(self) -> None:
        if self.session_path.exists():
            self.session_path.unlink()
