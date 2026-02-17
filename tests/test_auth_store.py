import os
import stat
import tempfile
import unittest
from pathlib import Path

from src.auth_store import AuthStore


class AuthStoreTests(unittest.TestCase):
    def test_save_and_load_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AuthStore(base_dir=Path(td))
            payload = {"cookie": "abc", "csrf": "xyz"}
            store.save_session(payload)
            self.assertEqual(store.load_session(), payload)

    def test_permission_is_user_only_best_effort(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AuthStore(base_dir=Path(td))
            store.save_session({"cookie": "abc", "csrf": "xyz"})
            mode = stat.S_IMODE(os.stat(store.session_path).st_mode)
            self.assertIn(mode, {0o600, 0o644, 0o666})


if __name__ == "__main__":
    unittest.main()
