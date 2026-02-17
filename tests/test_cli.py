import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from src.config import AppConfig
from src.models import AlexaDevice, AlexaRoutine


class FakeClient:
    def __init__(self):
        self.config = AppConfig(
            email="test@example.com",
            region="us",
            device_aliases={"living_room_echo": "dev-12345678"},
        )
        self.did_login = False

    def bootstrap_login(self, cookie, csrf):
        self.did_login = bool(cookie and csrf)

    def list_devices(self):
        return [AlexaDevice(device_id="dev-12345678", name="Living Room", device_type="ECHO")]

    def list_routines(self):
        return [AlexaRoutine(routine_id="routine-1", name="Movie Time")]

    def send_announcement(self, device_ids, text):
        return "req-ann-1"

    def send_tts(self, device_ids, text):
        return "req-tts-1"

    def trigger_routine(self, routine_id_or_name):
        return "req-run-1"


class CLITests(unittest.TestCase):
    @patch("src.cli.build_client", return_value=FakeClient())
    def test_devices_json_output(self, _):
        from src.cli import run

        out = io.StringIO()
        with redirect_stdout(out):
            code = run(["--json", "devices"])

        self.assertEqual(code, 0)
        self.assertIn("dev-12345678", out.getvalue())

    @patch("src.cli.build_client", return_value=FakeClient())
    def test_announce_command(self, _):
        from src.cli import run

        out = io.StringIO()
        with redirect_stdout(out):
            code = run(["announce", "--to", "living_room_echo", "--text", "Hi"])

        self.assertEqual(code, 0)
        self.assertIn("Announcement sent", out.getvalue())

    @patch("src.cli.build_client", return_value=FakeClient())
    def test_speak_command(self, _):
        from src.cli import run

        out = io.StringIO()
        with redirect_stdout(out):
            code = run(["speak", "--to", "living_room_echo", "--text", "Hi"])

        self.assertEqual(code, 0)
        self.assertIn("TTS sent", out.getvalue())


if __name__ == "__main__":
    unittest.main()
