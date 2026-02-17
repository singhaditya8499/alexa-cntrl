from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from src.models import AlexaDevice, AlexaRoutine


class AlexaBackend(ABC):
    @abstractmethod
    def authenticate(
        self, email: str, region: str, session_data: Optional[dict[str, Any]]
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def list_devices(self) -> list[AlexaDevice]:
        raise NotImplementedError

    @abstractmethod
    def list_routines(self) -> list[AlexaRoutine]:
        raise NotImplementedError

    @abstractmethod
    def send_announcement(self, device_ids: list[str], text: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def send_tts(self, device_ids: list[str], text: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def trigger_routine(self, routine_id: str) -> str:
        raise NotImplementedError

    def close(self) -> None:
        return None
