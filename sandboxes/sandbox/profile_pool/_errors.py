"""Pool failures. All are ValueErrors so HTTP routes keep answering 409 for a pool that cannot grant a hold."""


class PoolError(ValueError):
    """The Profile Pool refused or could not complete a transition; the message is safe to show an operator."""


class ProfileUnavailable(PoolError):
    """A Profile is held, in use, or not where the caller expected it."""


class SavedLoginUnreadable(PoolError):
    """The Profile's saved credentials could not be read."""


class SavedLoginMissing(SavedLoginUnreadable):
    """The Profile has no saved credentials."""
