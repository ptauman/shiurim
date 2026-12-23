"""Bringing a video from Google Drive instead of from this computer. One download at a time.

look()  - the name and size behind a Drive link, shown in the form before anything is downloaded.
start() - downloads into data/incoming in the background, and then hands the file over exactly like an uploaded one.
"""

import json
import re
import subprocess
import threading
import uuid

from app import paths
from app.worker.runner import NEW_GROUP, NO_WINDOW, PYTHON, kill_process_tree

COMMAND = [PYTHON, '-X', 'utf8', '-m', 'app.worker.drive_file']
LINK = re.compile(r'(?:drive|docs)\.google\.com/(?:.*?/d/|.*?[?&]id=)([A-Za-z0-9_-]{15,})')
FOLDER = re.compile(r'drive\.google\.com/.*?folders/')
LOOK_SECONDS = 120


class ImportFailed(Exception):
    """With a Hebrew explanation for the form."""


def file_id(link):
    link = link.strip()
    if FOLDER.search(link):
        raise ImportFailed('זה קישור לתיקייה. צריך קישור לסרטון עצמו.')
    found = LINK.search(link)
    if not found:
        raise ImportFailed('זה לא קישור לסרטון בגוגל דרייב.')
    return found.group(1)


def child(*arguments):
    log = (paths.DATA / 'drive-import.log').open('w', encoding='utf-8')
    with log:
        return subprocess.Popen([*COMMAND, *map(str, arguments)], cwd=paths.ROOT, stdout=subprocess.PIPE, stderr=log,
                                text=True, encoding='utf-8', errors='replace', creationflags=NO_WINDOW | NEW_GROUP)


def outcome(process, on_progress=lambda percent: None):
    """Read the child's lines until it ends, and return its result."""
    result = None
    for line in process.stdout:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if 'result' in message:
            result = message
        elif 'progress' in message:
            on_progress(message['progress'])
    process.wait()
    if result is None:
        raise ImportFailed('ההורדה מדרייב נעצרה.')
    if result['result'] != 'done':
        raise ImportFailed(result['reason'])
    return result


class Importer:
    def __init__(self):
        self.guard = threading.Lock()
        self.process = None
        self.thread = None
        self.cancelled = False
        self.current = None         # {title, percent, active, error, lesson_id} of the last download, for the form

    def state(self):
        return self.current

    @property
    def busy(self):
        return bool(self.current and self.current['active'])

    def look(self, link):
        drive_id = file_id(link)
        process = child('look', drive_id)
        timer = threading.Timer(LOOK_SECONDS, kill_process_tree, (process.pid,))
        timer.start()
        try:
            found = outcome(process)
        finally:
            timer.cancel()
        return dict(drive_id=drive_id, name=found['name'], size=found['size'])

    def start(self, drive_id, size, title, deliver):
        """size may be rounded. deliver(file, exact size) turns the downloaded file into a lesson and returns its id."""
        with self.guard:
            if self.busy:
                raise ImportFailed('סרטון אחר יורד עכשיו מדרייב. אפשר להוסיף עוד אחד כשהוא יסתיים.')
            self.cancelled = False
            self.current = dict(title=title, percent=0, active=True, error='', lesson_id=None)
        self.thread = threading.Thread(target=self.run, args=(drive_id, size, deliver), name='drive-import', daemon=True)
        self.thread.start()

    def run(self, drive_id, size, deliver):
        current, target = self.current, paths.INCOMING / f'{uuid.uuid4().hex}.part'
        try:
            with self.guard:
                if self.cancelled:
                    raise ImportFailed('')
                target.touch()              # while it exists, cleanup.py leaves Chrome's download alone
                self.process = child('fetch', drive_id, size, target)
            size = outcome(self.process, lambda percent: current.update(percent=percent))['size']
            if target.stat().st_size != size:
                raise ImportFailed('הסרטון לא ירד במלואו מדרייב. אפשר לנסות שוב.')
            with self.guard:            # from here on the lesson itself is cancelled, not the download
                if self.cancelled:
                    raise ImportFailed('')
                current['lesson_id'] = deliver(target, size)
        except Exception as error:
            current['error'] = 'ההורדה מדרייב בוטלה. שום דבר לא נשלח.' if self.cancelled else (
                str(error) or 'ההורדה מדרייב נכשלה.')
        finally:
            self.process = None
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass                    # data/incoming is emptied when the server starts
            current['active'] = False

    def cancel(self):
        with self.guard:
            if not self.busy or self.current['lesson_id']:
                return
            self.cancelled = True
            if self.process and self.process.poll() is None:
                kill_process_tree(self.process.pid)

    def close(self):
        """The server is closing: cancel, and wait until the part is deleted."""
        self.cancel()
        if self.thread:
            self.thread.join(15)


importer = Importer()
