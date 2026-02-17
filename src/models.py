from dataclasses import dataclass


@dataclass(frozen=True)
class AlexaDevice:
    device_id: str
    name: str
    device_type: str = "unknown"


@dataclass(frozen=True)
class AlexaRoutine:
    routine_id: str
    name: str
