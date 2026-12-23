"""A separate process that finds or downloads one video from Google Drive, through the publishing Chrome.

The importer starts it as:  python -m app.worker.drive_file look <file id>
                            python -m app.worker.drive_file fetch <file id> <size> <target file>
It prints JSON lines (progress, then one result). Killing it cancels the import: Chrome still finishes the
download by itself, and then cleanup.py deletes the file.

Why through Chrome: it is already logged in to Drive, and the API connection expires every 7 days. It is an ordinary
download, as if a person pressed "download anyway" (checked 23.12.2026: Google does not let a page read the file).
Chrome saves it in the "Downloads" folder of its profile, and from there it is moved away.
Another program may hold every new video in that folder open (Adobe Express Photos on this computer does). Then the
file is copied, and cleanup.py deletes the one in "Downloads" once it is free.
"""

import json
import os
import re
import shutil
import sys
import time
import traceback
import uuid
from pathlib import Path
from urllib.parse import unquote

from app import paths
from app.files import move_when_free
from app.steps.common import StepFailed, emit, log_error

DOWNLOADS = 'https://drive.usercontent.google.com/'
START_SECONDS = 60
STUCK_SECONDS = 5 * 60
VIDEO_NAMES = re.compile(r'\.(mp4|mov|mkv|avi|m4v|mts|m2ts|mxf|webm|wmv|mpg|mpeg|3gp|ts)$', re.I)
DOWNLOAD_ANYWAY = '#uc-download-link'       # shown for every file over 100 MB: "too large to scan for viruses"
NO_ACCESS = 'אין גישה לסרטון הזה בדרייב. צריך לשתף אותו עם החשבון של ההפצה, או לבדוק שהקישור נכון.'


def file_url(file_id):
    return f'{DOWNLOADS}download?id={file_id}&export=download&authuser=0'


# ── Chrome's "Downloads" folder ───────────────────────────────────────────────────────────────

def downloads_folder():
    """Where the publishing profile saves files: its own setting, or else the Windows folder (it can be moved)."""
    import winreg

    from app.connections import browser
    from app.settings import SETTINGS

    settings = {}
    if browser.mode() == 'extension':
        preferences = browser.chrome_user_data() / SETTINGS['browser']['chrome_profile'] / 'Preferences'
        settings = json.loads(preferences.read_text(encoding='utf-8')).get('download', {})
    if settings.get('prompt_for_download'):
        raise StepFailed('כרום מוגדר לשאול איפה לשמור כל קובץ. צריך לכבות את זה: הגדרות ← הורדות ← "לשאול איפה לשמור כל קובץ".')
    folder = settings.get('default_directory')
    if not folder:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            try:
                folder = os.path.expandvars(winreg.QueryValueEx(key, '{374DE290-123F-4565-9164-39C4925E467B}')[0])
            except OSError:
                folder = Path.home() / 'Downloads'
    if not Path(folder).is_dir():
        raise StepFailed(f'תיקיית ההורדות של כרום לא נמצאה: {folder}')
    return Path(folder)


def sizes(folder):
    found = {}
    for entry in os.scandir(folder):
        try:
            if entry.is_file():
                found[entry.name] = os.stat(entry.path).st_size     # entry.stat() is not updated while a file grows
        except OSError:
            pass                            # renamed right now
    return found


# ── One download ──────────────────────────────────────────────────────────────────────────────

def file_name(disposition):
    """The name in a Content-Disposition header. The filename* form is the one that holds Hebrew."""
    found = re.search(r"filename\*=(?:UTF-8|utf-8)''([^;]+)", disposition)
    if found:
        return unquote(found.group(1)).strip()
    found = re.search(r'filename="([^"]*)"', disposition)
    if not found:
        return ''
    try:                                    # Google puts the Hebrew name there as plain UTF-8 bytes
        return found.group(1).encode('latin-1').decode('utf-8').strip()
    except UnicodeError:
        return found.group(1).strip()


class Video:
    """The video's page on Google's download site. A large file has a page, with its name and about its size, and a
    "download anyway" button. A small one (up to 100 MB) starts downloading as soon as the address is opened.

    Chrome reports a download only by the answer that begins it, and cannot be told to stop it (checked 23.12.2026).
    So a note is written the moment it begins, and cleanup.py deletes the file if nobody took it."""

    def __init__(self, session, file_id, target=''):
        self.name, self.size, self.note, self.target = '', 0, None, target
        self.folder, self.opened = downloads_folder(), time.time()
        self.before = sizes(self.folder)
        self.page = session.new_page()
        self.page.on('response', self.answered)
        try:
            self.page.goto(file_url(file_id), wait_until='commit', timeout=20000)
        except Exception as error:          # a small file: there is no page to stay on
            log_error(f'goto: {str(error).splitlines()[0]}')
        self.wait(lambda: self.size or self.page.locator(DOWNLOAD_ANYWAY).count())

    def wait(self, ready):
        deadline = time.monotonic() + START_SECONDS
        while not ready():
            self.page.wait_for_timeout(300)     # not sleep: answers arrive only while Playwright is waiting
            elsewhere = not self.page.url.startswith((DOWNLOADS, 'about:blank'))    # a login page, or "request access"
            if time.monotonic() > deadline or elsewhere:
                raise StepFailed(NO_ACCESS)

    def answered(self, response):
        disposition = response.headers.get('content-disposition', '')
        if self.size or 'attachment' not in disposition or response.status != 200 or not response.url.startswith(DOWNLOADS):
            return
        self.name = re.sub(r'[/\\\0]', '-', file_name(disposition))
        self.size = int(response.headers.get('content-length') or 0)
        paths.DRIVE_DOWNLOADS.mkdir(parents=True, exist_ok=True)
        self.note = paths.DRIVE_DOWNLOADS / f'{uuid.uuid4().hex}.json'
        self.note.write_text(json.dumps(dict(folder=str(self.folder), name=self.name, size=self.size, since=self.opened,
                                             target=self.target)), encoding='utf-8')

    def written_on_page(self):
        """(name, size) from the page. The size is rounded there: "1.1G"."""
        line = self.page.locator('.uc-name-size')
        name, text = line.locator('a').inner_text().strip(), line.inner_text()
        size = re.search(r'\(([\d.,]+)\s*([KMGT])B?\)\s*$', text)
        if not size:
            raise StepFailed(f'לא הצלחתי לקרוא את גודל הסרטון בדרייב: {text}')
        return name, int(float(size[1].replace(',', '.')) * 1024 ** ('KMGT'.index(size[2]) + 1))

    def download(self):
        if not self.size:
            self.page.locator(DOWNLOAD_ANYWAY).click(no_wait_after=True)
            self.wait(lambda: self.size)

    def progress(self):
        """(the finished file or None, bytes so far)."""
        new = {name: size for name, size in sizes(self.folder).items() if name not in self.before}
        finished = [name for name, size in new.items() if size == self.size and same_name(name, self.name)]
        growing = [size for name, size in new.items() if name.endswith('.crdownload')]
        return self.folder / finished[0] if finished else None, max(growing, default=0)


def same_name(name, wanted):
    """Chrome adds " (1)" when the name is taken, and changes characters that Windows does not allow."""
    name = re.sub(r' \(\d+\)(?=\.[^.]*$)', '', name)
    plain = lambda text: re.sub(r'[^\w.]', '', text.replace('_', ''))
    return plain(name) == plain(wanted) or plain(name) == plain(re.sub(r' \(\d+\)(?=\.[^.]*$)', '', wanted))


def look(session, file_id):
    video = Video(session, file_id)
    name, size = (video.name, video.size) if video.size else video.written_on_page()
    if not VIDEO_NAMES.search(name):
        raise StepFailed(f'הקובץ "{name}" הוא לא סרטון.')
    return dict(name=name, size=size)


def fetch(session, file_id, size, target):
    """size is what look() found, maybe rounded. Returns the exact one."""
    video = Video(session, file_id, target)
    video.download()
    if abs(video.size - size) > size * .1:
        raise StepFailed('הסרטון בדרייב השתנה מאז שנבחר בטופס. צריך לבחור אותו שוב.')
    last, moved = -1, time.monotonic()
    while True:
        path, done = video.progress()
        if path:
            break
        if done != last:
            last, moved = done, time.monotonic()
            emit(progress=min(99, int(done * 100 / video.size)))
        elif time.monotonic() - moved > STUCK_SECONDS:
            raise StepFailed('ההורדה מדרייב נתקעה. צריך לבדוק את האינטרנט ולנסות שוב.')
        video.page.wait_for_timeout(700)
    try:
        move_when_free(path, target, seconds=5)
        video.note.unlink(missing_ok=True)
    except OSError:                         # held open by another program, or "Downloads" is on another disk
        shutil.copyfile(path, target)       # the note stays, so what is in "Downloads" is deleted once it is free
    return dict(size=video.size)


def main(action, file_id, *rest):
    from app.connections import browser

    with browser.session() as session:
        return look(session, file_id) if action == 'look' else fetch(session, file_id, int(rest[0]), rest[1])


def run(work):
    """Call work() and report its outcome as the last line."""
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    try:
        emit(result='done', **work())
    except StepFailed as failure:
        if failure.__cause__:
            log_error(f'{type(failure.__cause__).__name__}: {failure.__cause__}')
        emit(result='failed', reason=str(failure))
    except Exception as error:
        log_error(traceback.format_exc())
        emit(result='failed', reason=f'שגיאה לא צפויה ({type(error).__name__}): {error}'[:300])


if __name__ == '__main__':
    run(lambda: main(*sys.argv[1:]))
