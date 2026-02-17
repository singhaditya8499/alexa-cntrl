import tempfile
import unittest
from pathlib import Path

from src.alexa_client import AlexaClient
from src.auth_store import AuthStore
from src.backends.base import AlexaBackend
from src.config import AppConfig
from src.errors import AuthError, NotFoundError
from src.models import AlexaDevice, AlexaRoutine


class FakeBackend(AlexaBackend):
    def __init__(self):
        self.auth_calls = 0
        self.last_announcement = None
        self.last_tts = None
        self.last_routine = None

    def authenticate(self, email, region, session_data):
        self.auth_calls += 1
        if not session_data:
            raise AuthError("missing session")
        return session_data

    def list_devices(self):
        return [AlexaDevice(device_id="dev-12345678", name="Living Room Echo", device_type="ECHO")]

    def list_routines(self):
        return [AlexaRoutine(routine_id="routine-1", name="Movie Time")]

    def send_announcement(self, device_ids, text):
        self.last_announcement = (device_ids, text)
        return "req-ann-1"

    def send_tts(self, device_ids, text):
        self.last_tts = (device_ids, text)
        return "req-tts-1"

    def trigger_routine(self, routine_id):
        self.last_routine = routine_id
        return "req-run-1"


class AlexaClientTests(unittest.TestCase):
    def _build_client(self):
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        store = AuthStore(base_dir=root / ".runtime")
        config = AppConfig(email="test@example.com", region="us", device_aliases={})
        backend = FakeBackend()
        client = AlexaClient(config=config, auth_store=store, backend=backend)
        return td, client, backend

    def test_bootstrap_login_and_announcement(self):
        td, client, backend = self._build_client()
        self.addCleanup(td.cleanup)

        client.bootstrap_login(cookie="cookie", csrf="csrf")
        req = client.send_announcement(["dev-12345678"], "hello")

        self.assertEqual(req, "req-ann-1")
        self.assertEqual(backend.last_announcement, (["dev-12345678"], "hello"))

    def test_trigger_routine_by_name(self):
        td, client, backend = self._build_client()
        self.addCleanup(td.cleanup)

        client.bootstrap_login(cookie="cookie", csrf="csrf")
        req = client.trigger_routine("movie time")

        self.assertEqual(req, "req-run-1")
        self.assertEqual(backend.last_routine, "routine-1")

    def test_send_tts(self):
        td, client, backend = self._build_client()
        self.addCleanup(td.cleanup)

        client.bootstrap_login(cookie="cookie", csrf="csrf")
        req = client.send_tts(["dev-12345678"], "hello tts")

        self.assertEqual(req, "req-tts-1")
        self.assertEqual(backend.last_tts, (["dev-12345678"], "hello tts"))

    def test_trigger_routine_not_found(self):
        td, client, _ = self._build_client()
        self.addCleanup(td.cleanup)

        client.bootstrap_login(cookie="cookie", csrf="csrf")
        with self.assertRaises(NotFoundError):
            client.trigger_routine("Nope")


if __name__ == "__main__":
    unittest.main()
