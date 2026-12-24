"""The worker: picks the next step, runs it as a child process, records the outcome, and cancels on request.

Two lanes run side by side:
  media    - conversion only (CPU heavy)
  delivery - every other step, one at a time (they share the browser and the accounts)
So one lesson can convert while an earlier one is being delivered."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from app import paths
from app.lessons import database, plan, status
from app.worker import cleanup

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# The server may run under pythonw.exe (no window). Its steps still need python.exe with a hidden console:
# without one, every program they start (Playwright's node, FFmpeg) would open a window of its own.
PYTHON = str(Path(sys.executable).with_name('python.exe')) if os.name == 'nt' else sys.executable
NEW_GROUP = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)


def kill_process_tree(pid):
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, creationflags=NO_WINDOW)
    else:
        import signal
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


def turn(candidate):
    """Who goes first when several lessons wait for the delivery lane: a quick WhatsApp message never waits behind
    another lesson's heavy upload, and the source for the archive, the slowest one, never holds up another lesson.
    Otherwise the oldest lesson first."""
    lesson, step = candidate
    return not step['key'].startswith('whatsapp_'), step['key'] == 'drive_archive', lesson['id']


class Lane:
    def __init__(self, name):
        self.name = name
        self.thread = None
        self.process = None
        self.lesson_id = None
        self.key = None
        self.stopped = False

    @property
    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, lesson_id, key):
        with database.connect() as db:
            step = database.get_step(db, lesson_id, key)
            database.set_step(db, lesson_id, key, state='running', percent=None, detail='',
                              attempts=step['attempts'] + 1, due_at=None)
            lesson = database.get_lesson(lesson_id, db)
            label = (plan.find(lesson, key) or {}).get('label', key)
            database.log(db, lesson_id, f'התחיל: {label}')
            status.refresh(db, lesson_id)
        self.lesson_id, self.key, self.stopped = lesson_id, key, False
        self.thread = threading.Thread(target=self.run, name=f'lane-{self.name}', daemon=True)
        self.thread.start()

    def stop(self):
        """Kill the running step and everything it started (FFmpeg, Chrome scripts, Codex)."""
        self.stopped = True
        if self.process and self.process.poll() is None:
            kill_process_tree(self.process.pid)

    def run(self):
        result = None
        lesson = database.get_lesson(self.lesson_id)
        folder = Path(lesson['folder'])
        folder.mkdir(parents=True, exist_ok=True)
        try:
            with (folder / paths.LESSON_LOG).open('a', encoding='utf-8') as log:
                self.process = subprocess.Popen(
                    [PYTHON, '-X', 'utf8', '-m', 'app.worker.step_process', str(self.lesson_id), self.key],
                    cwd=paths.ROOT, stdout=subprocess.PIPE, stderr=log, text=True, encoding='utf-8',
                    errors='replace', creationflags=NO_WINDOW | NEW_GROUP, start_new_session=os.name != 'nt')
                last_progress = 0
                for line in self.process.stdout:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        log.write(line)
                        continue
                    if 'result' in message:
                        result = message
                    elif time.monotonic() - last_progress > .7 or message.get('progress') == 100:
                        last_progress = time.monotonic()
                        with database.connect() as db:
                            database.set_step(db, self.lesson_id, self.key,
                                              percent=message.get('progress'), detail=message.get('detail', ''))
                self.process.wait()
        except Exception as error:
            result = dict(result='failed', reason=f'לא ניתן להפעיל את השלב: {error}')
        finally:
            self.finish(result)

    def finish(self, result):
        with database.connect() as db:
            lesson = database.get_lesson(self.lesson_id, db)
            step = plan.find(lesson, self.key)
            label = step['label'] if step else self.key
            safe = step is None or step['action'] in plan.SAFE_TO_RESTART
            if result and result.get('data'):
                database.update_lesson(db, self.lesson_id, media_info=dict(lesson['media_info'], **result['data']))
            if self.stopped and not (result and result['result'] == 'done'):
                state = 'pending' if safe else 'uncertain'
                detail = ('נעצר באמצע. יתחיל מחדש בהמשך.' if safe
                          else 'נעצר באמצע הפעולה. צריך לבדוק באתר אם היא בוצעה, ואז ללחוץ "בוצע ידנית" או "לנסות שוב".')
                # A stopped attempt does not count (Kol HaLashon's single retry depends on the count).
                attempts = max(0, database.get_step(db, self.lesson_id, self.key)['attempts'] - 1)
                database.set_step(db, self.lesson_id, self.key, state=state, percent=None, detail=detail,
                                  attempts=attempts)
                database.log(db, self.lesson_id, f'נעצר: {label}')
            elif result is None:
                # The step's process died. If it may have sent something, a person has to look before another attempt.
                advice = '' if safe else ' צריך לבדוק באתר אם הפעולה בוצעה, ואז ללחוץ "בוצע ידנית" או "לנסות שוב".'
                database.set_step(db, self.lesson_id, self.key, state='failed' if safe else 'uncertain', percent=None,
                                  detail=f'השלב הסתיים בלי תוצאה. פרטים ב{paths.LESSON_LOG}.{advice}')
                database.log(db, self.lesson_id, f'נכשל: {label} (הסתיים בלי תוצאה)')
            elif result['result'] == 'done':
                database.set_step(db, self.lesson_id, self.key, state='done', percent=100, detail='',
                                  receipt=result.get('receipt') or '')
                database.log(db, self.lesson_id, f'הושלם: {label} — {result.get("receipt", "")}')
            elif result['result'] == 'waiting':
                due = time.time() + result['minutes'] * 60
                database.set_step(db, self.lesson_id, self.key, state='waiting', percent=None, due_at=due,
                                  detail=f'{result["reason"]} ניסיון נוסף ב-{time.strftime("%H:%M", time.localtime(due))}.')
                database.log(db, self.lesson_id, f'נדחה: {label} — {result["reason"]}')
            elif result['result'] == 'uncertain':
                database.set_step(db, self.lesson_id, self.key, state='uncertain', percent=None, detail=result['reason'])
                database.log(db, self.lesson_id, f'לא ברור אם בוצע: {label} — {result["reason"]}')
            else:
                database.set_step(db, self.lesson_id, self.key, state='failed', percent=None, detail=result['reason'])
                database.log(db, self.lesson_id, f'נכשל: {label} — {result["reason"]}')
            status.refresh(db, self.lesson_id)
        self.process = None


class Runner:
    def __init__(self):
        self.lanes = {'media': Lane('media'), 'delivery': Lane('delivery')}
        self.next_cleanup = 0
        self.guard = threading.Lock()       # stop() and tick() never run together
        self.stopping = False

    def start(self):
        recover()
        threading.Thread(target=self.loop, name='runner', daemon=True).start()

    def loop(self):
        while True:
            try:
                with self.guard:
                    if self.stopping:
                        return
                    self.tick()
                if time.time() >= self.next_cleanup:
                    self.next_cleanup = time.time() + 30
                    cleanup.delete_old_files()
                    cleanup.delete_drive_downloads()
            except Exception:
                import traceback
                traceback.print_exc()
            time.sleep(1.5)

    def tick(self):
        with database.connect() as db:
            rows = db.execute('select id from lessons where files_deleted=0 order by id').fetchall()
            lessons = [(database.get_lesson(row['id'], db), database.get_steps(db, row['id'])) for row in rows]
        for lane in self.lanes.values():
            if lane.busy:
                current = next((lesson for lesson, _ in lessons if lesson['id'] == lane.lesson_id), None)
                if current is None or current['cancelled']:
                    lane.stop()
                continue
            candidates = [(lesson, step) for lesson, steps in lessons
                          if (step := database.runnable_step(lesson, steps, lane.name))]
            if candidates:
                lesson, step = min(candidates, key=turn)
                lane.start(lesson['id'], step['key'])

    def stop(self):
        """The server is closing: end the running steps and discard the lessons that were cut off."""
        with self.guard:
            self.stopping = True
        cut_off = {lane.lesson_id for lane in self.lanes.values() if lane.busy}
        deadline = time.monotonic() + 15
        while any(lane.busy for lane in self.lanes.values()) and time.monotonic() < deadline:
            for lane in self.lanes.values():
                if lane.busy:
                    lane.stop()
            time.sleep(.2)
        discard_cut_off(cut_off)

    def running_step(self, lesson_id):
        return [lane.key for lane in self.lanes.values() if lane.busy and lane.lesson_id == lesson_id]


def discard_cut_off(lesson_ids):
    """The server stopped in the middle of these lessons: cancel them and delete all their files, so nothing half done
    stays behind or goes on by itself later. The record of what was already sent stays, and the video can be
    submitted again. Lessons that did not start yet, or that only wait for a scheduled retry, are not touched."""
    with database.connect() as db:
        rows = db.execute('select id from lessons where cancelled=0 and files_deleted=0').fetchall()
        for row in rows:
            lesson = database.lesson_with_steps(db, row['id'])
            between_steps = lesson['status'] == 'queued' and any(step['state'] != 'pending' for step in lesson['steps'])
            if row['id'] not in lesson_ids and not between_steps:
                continue
            database.update_lesson(db, row['id'], cancelled=1)
            for _ in range(20):
                try:
                    cleanup.delete_media(lesson['folder'])
                    database.update_lesson(db, row['id'], files_deleted=1)
                    break
                except OSError:             # a program that was just stopped may hold a file for another moment
                    time.sleep(.25)
            database.log(db, row['id'], 'השרת נכבה באמצע העבודה. השיעור בוטל והקבצים שלו נמחקו. אפשר להכניס את הסרטון מחדש.')
            status.refresh(db, row['id'])


def recover():
    """After the server was closed in the middle of a step without the stop button (a crash, a power failure)."""
    cut_off = set()
    with database.connect() as db:
        for row in db.execute("select lesson_id, key from steps where state='running'").fetchall():
            lesson = database.get_lesson(row['lesson_id'], db)
            step = plan.find(lesson, row['key'])
            safe = step is None or step['action'] in plan.SAFE_TO_RESTART
            database.set_step(db, row['lesson_id'], row['key'], state='pending' if safe else 'uncertain',
                              percent=None,
                              detail='' if safe else 'השרת נסגר באמצע הפעולה. צריך לבדוק באתר אם היא בוצעה.')
            database.log(db, row['lesson_id'], f'השרת הופעל מחדש באמצע השלב {step["label"] if step else row["key"]}')
            status.refresh(db, row['lesson_id'])
            cut_off.add(row['lesson_id'])
    discard_cut_off(cut_off)
