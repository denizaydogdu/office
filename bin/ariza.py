"""Why a run did not start, go on or end well, in the same words for every runner (docs/developer/runners.md).

A runner raises Ariza (its own Hata classes are subclasses) with one of these kinds; callers decide by the kind, never by
the message, which is for people.
"""
BUSY = "busy"  # a turn is going: keep the message, try again
UNCONFIRMED = "unconfirmed"  # something may still run: never start a second runner
QUOTA = "quota"  # the provider's limit, or prepaid credit that is gone
AUTH = "auth"  # missing or refused login
MISSING = "missing"  # a program, a switch or the conversation it would continue is not there
REFUSED = "refused"  # the office's own rule: the job stops, no other runner gets it
CLOSED = "closed"  # the job takes no more turns (cancelled, finished): the message is dropped
LIMIT = "limit"  # the job's own cap
TIMEOUT = "timeout"  # one turn took too long
DIED = "died"  # ended without a result
ERROR = "error"  # anything else

HANDOVER = (QUOTA, AUTH, MISSING)  # another runner could do the job (yurutucu.handover says who decides)


class Ariza(Exception):
    tur = ERROR

    def __init__(self, text="", tur=None):
        super().__init__(text)
        if tur is not None:
            self.tur = tur
