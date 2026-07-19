class BoardError(Exception):
    """Base exception for board errors."""


class TaskNotFound(BoardError):
    """Raised when a task cannot be found."""


class InvalidTransition(BoardError):
    """Raised when a state transition is not allowed."""


class TaskNotEligible(BoardError):
    """Raised when a task cannot be claimed yet."""


class LockError(BoardError):
    """Raised when a task lock cannot be acquired."""
