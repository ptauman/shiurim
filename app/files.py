"""File helpers shared by the whole app."""

import os
import time


def move_when_free(source, target, seconds=120):
    """os.replace, retried. Right after a large file is written or read, Windows (usually the antivirus scan)
    can keep it locked for a while, and a single os.replace then fails with PermissionError."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
