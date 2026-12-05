"""Typed conversion errors for the HL7 -> FHIR bridge."""


class ConversionError(Exception):
    """Raised when a message cannot be safely converted.

    Attributes:
        code: Stable, PHI-free error code.
        message: Human-readable, PHI-free description.
    """

    def __init__(self, code: str, message: str) -> None:
        if not isinstance(code, str) or not code:
            raise ValueError("ConversionError.code must be a non-empty string")
        if not isinstance(message, str) or not message:
            raise ValueError("ConversionError.message must be a non-empty string")
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")
