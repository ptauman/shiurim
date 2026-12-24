"""What every step receives (Context) and how a step reports progress, success, failure or "try later"."""

import json
import os
import shutil
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from app import paths
from app.lessons import plan


class StepFailed(Exception):
    """A failure with a clear Hebrew explanation for the person reading the form."""


class StepUncertain(Exception):
    """The action may or may not have happened (sent, but no confirmation). A person must check."""


class TryLater(Exception):
    """The destination is not ready yet (for example, the daily record is not on the site yet).

    data: what the next attempt has to know. It is kept in lesson['media_info']."""

    def __init__(self, reason, minutes, data=None):
        super().__init__(reason)
        self.minutes = minutes
        self.data = data


@dataclass
class Context:
    lesson: dict
    step: dict                    # key, label, action, params (from plan.build)
    attempts: int                 # how many times this step has started, including now
    steps: list = field(default_factory=list)   # every step of the lesson with its state and receipt

    @property
    def folder(self):
        return Path(self.lesson['folder'])

    @property
    def dry_run(self):
        """Set by "python -m app try-step": do everything except the final send / save click."""
        return os.environ.get('PUBLISH_DRY_RUN') == '1'

    @property
    def params(self):
        return self.step['params']

    def report(self, percent=None, detail=''):
        """Progress for the form. percent=None shows a moving bar without a number."""
        emit(progress=percent, detail=detail)

    def file(self, role):
        if role == 'source':
            path = self.folder / (paths.LESSON_FILES['source'] + plan.source_extension(self.lesson))
        else:
            path = self.folder / paths.LESSON_FILES[role]
        if not path.is_file():
            raise StepFailed(f'הקובץ "{path.name}" חסר בתיקיית השיעור. אולי נמחק.')
        return path

    @contextmanager
    def file_named(self, role, name):
        """The same file under the name the recipients should see (a hard link, no copy of the bytes)."""
        original = self.file(role)
        folder = self.folder / paths.SEND_NAMES
        folder.mkdir(exist_ok=True)
        named = folder / name
        named.unlink(missing_ok=True)
        try:
            os.link(original, named)
        except OSError:
            shutil.copy2(original, named)
        try:
            yield named
        finally:
            try:
                named.unlink(missing_ok=True)
            except OSError:
                pass    # still held by Chrome or a virus scan. It must not replace the step's real outcome.


def emit(**message):
    print(json.dumps(message, ensure_ascii=False), flush=True)


def log_error(text):
    print(text, file=sys.stderr, flush=True)
