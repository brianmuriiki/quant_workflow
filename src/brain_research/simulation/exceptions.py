"""Explicit exception types for the simulation engine."""

from __future__ import annotations


class SimulationError(Exception):
    """Base class for simulation engine failures."""


class SimulationPolicyError(SimulationError):
    """The configured simulation policy does not allow the requested action."""


class SimulationDisabledError(SimulationPolicyError):
    """Simulation mode is disabled in configuration."""


class SimulationDryRunError(SimulationPolicyError):
    """A live submission was attempted while the policy is in dry-run mode."""


class LiveConfirmationRequired(SimulationPolicyError):
    """Explicit confirmation is required before the first live submission."""


class QueueRejectionError(SimulationError):
    """A candidate cannot enter the simulation queue."""


class DuplicateCandidateError(QueueRejectionError):
    """An identical candidate fingerprint is already queued or submitted."""


class SubmissionLimitError(SimulationError):
    """Configured submission or concurrency limits have been reached."""


class ApiAdapterError(SimulationError):
    """Base class for BRAIN API adapter errors."""


class RateLimitError(ApiAdapterError):
    """HTTP 429 or an equivalent rate-limit response was received."""

    def __init__(self, message, retry_after=None, metadata=None):
        super().__init__(message)
        self.retry_after = retry_after
        self.metadata = metadata or {}


class AuthenticationExpiredError(ApiAdapterError):
    """The BRAIN session is missing, expired, or unauthorized."""

    def __init__(self, message, metadata=None):
        super().__init__(message)
        self.metadata = metadata or {}


class SubmissionRejectedError(ApiAdapterError):
    """BRAIN explicitly rejected a simulation submission request."""

    def __init__(self, message, status_code=None, validation_errors=None,
                 metadata=None):
        super().__init__(message)
        self.status_code = status_code
        self.validation_errors = validation_errors or []
        self.metadata = metadata or {}


class AmbiguousSubmissionError(ApiAdapterError):
    """A submission POST may or may not have been accepted.

    The request must never be automatically resubmitted when this is raised.
    """

    def __init__(self, message, metadata=None):
        super().__init__(message)
        self.metadata = metadata or {}


class PollingNetworkError(ApiAdapterError):
    """A poll GET failed due to a network or transient transport problem."""

    def __init__(self, message, metadata=None):
        super().__init__(message)
        self.metadata = metadata or {}


class MalformedResponseError(ApiAdapterError):
    """The server returned a response that did not match the expected shape."""

    def __init__(self, message, metadata=None):
        super().__init__(message)
        self.metadata = metadata or {}


class AlphaDetailsUnavailableError(ApiAdapterError):
    """Alpha details could not be retrieved yet."""

    def __init__(self, message, retry_after=None, metadata=None):
        super().__init__(message)
        self.retry_after = retry_after
        self.metadata = metadata or {}


class SimulationTimeoutError(SimulationError):
    """Polling exceeded the configured maximum wait period."""
