class AlexaControlError(Exception):
    """Base error for the Alexa control tool."""


class ConfigError(AlexaControlError):
    """Raised when app configuration is invalid."""


class AuthError(AlexaControlError):
    """Raised when authentication fails or session is invalid."""


class NotFoundError(AlexaControlError):
    """Raised when a requested entity cannot be resolved."""


class ApiError(AlexaControlError):
    """Raised for backend/API communication errors."""

    def __init__(self, message: str, retriable: bool = False):
        super().__init__(message)
        self.retriable = retriable
