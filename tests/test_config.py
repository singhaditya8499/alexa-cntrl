import json
import tempfile
import unittest
from pathlib import Path

from src.config import load_config, resolve_device_targets
from src.errors import NotFoundError


class ConfigTests(unittest.TestCase):
    def test_load_config_with_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".env").write_text("ALEXA_EMAIL=test@example.com\nALEXA_REGION=us\n", encoding="utf-8")
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "config" / "devices.json").write_text(
                json.dumps({"living_room_echo": "dev-12345678"}), encoding="utf-8"
            )

            cfg = load_config(root)
            self.assertEqual(cfg.email, "test@example.com")
            self.assertEqual(cfg.region, "us")
            self.assertEqual(cfg.device_aliases["living_room_echo"], "dev-12345678")

    def test_resolve_targets_with_alias_and_id(self) -> None:
        aliases = {"kitchen": "dev-11112222"}
        targets = resolve_device_targets("kitchen, dev-33334444", aliases)
        self.assertEqual(targets, ["dev-11112222", "dev-33334444"])

    def test_resolve_unknown_alias(self) -> None:
        with self.assertRaises(NotFoundError):
            resolve_device_targets("bedroom", {"kitchen": "dev-12345678"})


if __name__ == "__main__":
    unittest.main()
