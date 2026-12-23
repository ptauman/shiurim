"""Deletes the media files of finished lessons, per settings.toml. log.txt is always kept."""

import json
import shutil
import time
from pathlib import Path

from app import paths
from app.lessons import database
from app.settings import SETTINGS

KEEP = {paths.LESSON_LOG}
FORGET_DOWNLOAD_AFTER = 24 * 3600


def delete_media(folder):
    """Delete everything in a lesson folder except log.txt. Never leaves the folder."""
    folder = Path(folder).resolve()
    if folder.parent != paths.LESSONS.resolve() or not folder.is_dir():
        return
    for item in folder.iterdir():
        if item.name in KEEP or item.is_symlink():
            continue
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink(missing_ok=True)


def delete_drive_downloads():
    """Files that Chrome downloaded from Drive for us and nobody needs any more: the import was cancelled, or the file
    was copied because another program held it. Only a file with the same name and exact size, created since then,
    and one file for each note."""
    from app.worker.drive_file import same_name

    for note in paths.DRIVE_DOWNLOADS.glob('*.json'):
        wanted = json.loads(note.read_text(encoding='utf-8'))
        if wanted['target'] and Path(wanted['target']).exists():
            continue                        # the import is still working on it
        try:
            found = [(file.stat().st_ctime, file) for file in Path(wanted['folder']).iterdir()
                     if same_name(file.name, wanted['name']) and file.stat().st_size == wanted['size']
                     and file.stat().st_ctime >= wanted['since']]
            if found:
                min(found)[1].unlink()
        except OSError:
            found = []                      # still open in another program: the next round tries again
        if found or time.time() - wanted['since'] > FORGET_DOWNLOAD_AFTER:
            note.unlink(missing_ok=True)


def delete_old_files():
    days = SETTINGS['files']
    with database.connect() as db:
        rows = db.execute('select id from lessons where finished_at is not null and files_deleted=0').fetchall()
        for row in rows:
            lesson = database.lesson_with_steps(db, row['id'])
            if lesson['status'] not in ('done', 'attention', 'cancelled'):
                continue
            keep = days['keep_days_after_success'] if lesson['status'] == 'done' else days['keep_days_after_failure']
            if time.time() - lesson['finished_at'] < keep * 86400:
                continue
            try:
                delete_media(lesson['folder'])
            except OSError:
                continue            # a file is open in another program: the next round tries again
            database.update_lesson(db, row['id'], files_deleted=1)
            database.log(db, row['id'], 'קובצי הווידאו נמחקו אוטומטית')
