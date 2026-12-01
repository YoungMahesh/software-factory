"""Errors whose messages are fixed text and therefore safe to return and to log."""


class Rejected(ValueError):
    """A value was refused, by a validator or a verify hook; the message never contains the value."""


class Unavailable(Exception):
    """A verify hook could not reach its service, so the value's validity is unknown."""
