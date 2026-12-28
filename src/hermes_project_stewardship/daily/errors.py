"""What the daily check tells a person who asked for something that cannot be done."""
from __future__ import annotations


class DailyCheckError(ValueError):
    """A request that cannot be done, in words for the person who made it."""


class NotThere(DailyCheckError):
    """It asked for something that does not exist, or no longer does."""
