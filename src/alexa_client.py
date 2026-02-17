from __future__ import annotations

import time
from typing import Callable, Optional, TypeVar

from src.auth_store import AuthStore
from src.backends.alexapy_backend import AlexapyBackend
from src.backends.base import AlexaBackend
from src.config import AppConfig
from src.errors import ApiError, AuthError, NotFoundError
from src.models import AlexaDevice, AlexaRoutine

T = TypeVar("T")


class AlexaClient:
    def __init__(
        self,
        config: AppConfig,
        auth_store: AuthStore,
        backend: Optional[AlexaBackend] = None,
        max_retries: int = 3,
        retry_backoff_seconds: float = 0.5,
    ):
        self.config = config
        self.auth_store = auth_store
        self.backend = backend or AlexapyBackend()
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._authenticated = False

    def bootstrap_login(self, cookie: str, csrf: str) -> None:
        self.auth_store.save_session({"cookie": cookie.strip(), "csrf": csrf.strip()})
        self._authenticated = False
        self._ensure_authenticated()

    def _ensure_authenticated(self) -> None:
        if self._authenticated:
            return

        session = self.auth_store.load_session()
        session = self.backend.authenticate(
            email=self.config.email,
            region=self.config.region,
            session_data=session,
        )
        self.auth_store.save_session(session)
        self._authenticated = True

    def _with_retry(self, operation: Callable[[], T]) -> T:
        self._ensure_authenticated()

        attempt = 0
        while True:
            attempt += 1
            try:
                return operation()
            except ApiError as exc:
                if not exc.retriable or attempt >= self.max_retries:
                    raise
                time.sleep(self.retry_backoff_seconds * attempt)
            except AuthError:
                # Session may have expired. Try a single re-auth from persisted session.
                if attempt >= self.max_retries:
                    raise
                self._authenticated = False
                time.sleep(self.retry_backoff_seconds * attempt)

    def list_devices(self) -> list[AlexaDevice]:
        return self._with_retry(self.backend.list_devices)

    def list_routines(self) -> list[AlexaRoutine]:
        return self._with_retry(self.backend.list_routines)

    def send_announcement(self, device_ids: list[str], text: str) -> str:
        if not text.strip():
            raise NotFoundError("Announcement text cannot be empty.")
        return self._with_retry(lambda: self.backend.send_announcement(device_ids=device_ids, text=text.strip()))

    def send_tts(self, device_ids: list[str], text: str) -> str:
        if not text.strip():
            raise NotFoundError("TTS text cannot be empty.")
        return self._with_retry(lambda: self.backend.send_tts(device_ids=device_ids, text=text.strip()))

    def trigger_routine(self, routine_id_or_name: str) -> str:
        query = routine_id_or_name.strip()
        if not query:
            raise NotFoundError("Routine id/name cannot be empty.")

        routines = self.list_routines()
        for routine in routines:
            if routine.routine_id == query:
                return self._with_retry(lambda: self.backend.trigger_routine(routine.routine_id))

        lowered = query.casefold()
        for routine in routines:
            if routine.name.casefold() == lowered:
                return self._with_retry(lambda: self.backend.trigger_routine(routine.routine_id))

        raise NotFoundError(f"Routine '{routine_id_or_name}' not found. Run `alexa routines`.")

    def close(self) -> None:
        self.backend.close()
