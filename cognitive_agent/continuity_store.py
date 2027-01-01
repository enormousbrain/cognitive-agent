"""Keep the synthetic continuity journal separate from social feedback."""
from .continuity import validate_journal
from .social_store import versioned_record


def _check_append(previous, journal):
    events = journal["events"]
    if previous is None:
        if events and (len(events) != 1 or events[0][0] != "arrive"):
            raise ValueError("Start with the opening or one arrival")
    elif not events or {**journal, "events": events[:-1]} != previous:
        raise ValueError("Append one event to the current continuity journal")


def handle(data, path):
    return versioned_record(data, path, "journal", validate_journal, _check_append)
