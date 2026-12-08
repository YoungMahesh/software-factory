"""Errors whose messages are fixed text and therefore safe to return and to log."""


class Rejected(ValueError):
    """A value was refused, by a validator or a verify hook; the message never contains the value."""


class Unavailable(Exception):
    """A verify hook could not reach its service, so the value's validity is unknown."""


class Conflict(Exception):
    """A change was refused because of the current state (a name taken, a profile still in use); the message is fixed text."""


class UnknownProfile(KeyError):
    """No stored Modal Profile has this name."""


class UnknownLoginAttempt(KeyError):
    """No live Modal sign-in attempt has this ID, or the backend that held it restarted."""
