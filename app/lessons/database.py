"""SQLite storage: lessons, their steps, and an event log per lesson.

A lesson has no stored status. lesson_status() derives it from the steps every time,
so there are never two sources of truth that can disagree."""

import datetime as dt
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from app import paths
from app.lessons import plan

SCHEMA = '''
create table if not exists lessons(
    id integer primary key,
    created_at text not null,
    day text not null,              -- submission date in Jerusalem
    kind text not null,             -- daf / chumash / sfat / other
    language text not null,         -- he / yi
    detail text not null,           -- daf: pages · chumash: part of the parsha · sfat: year of the passage (e.g. תרנ"ח)
    title text not null,
    note text not null,
    parsha text not null,
    tractate text not null,
    original_name text not null,
    source_bytes integer not null,
    fingerprint text not null,      -- original name + size + modification time, to warn about duplicates
    folder text not null,
    kolhalashon_folder text not null default '',  -- "other" lessons: folder path under the language folder
    drive_id text not null default '',            -- the Google Drive file this lesson was imported from
    cancelled integer not null default 0,
    media_info text not null default '{}',
    finished_at real,
    files_deleted integer not null default 0
);
create table if not exists steps(
    lesson_id integer not null,
    position integer not null,
    key text not null,
    state text not null,            -- see STEP_STATES
    percent integer,
    detail text not null default '',
    receipt text not null default '',
    attempts integer not null default 0,
    due_at real,
    updated_at real,
    primary key(lesson_id, key)
);
create table if not exists events(
    id integer primary key,
    lesson_id integer not null,
    at text not null,
    text text not null
);
create table if not exists codex_tasks(
    token text primary key,
    lesson_id integer not null,
    step text not null,
    created_at real not null,
    result text,                    -- done / failed
    detail text
);
'''

STEP_STATES = ('pending', 'running', 'done', 'failed', 'uncertain', 'waiting', 'skipped')
FINAL_STATES = ('done', 'failed', 'uncertain', 'skipped')


@contextmanager
def connect():
    connection = sqlite3.connect(paths.DATABASE, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def create():
    paths.ensure_folders()
    with connect() as db:
        db.execute('pragma journal_mode=wal')
        db.executescript(SCHEMA)
        columns = {row[1] for row in db.execute('pragma table_info(lessons)')}
        if 'kolhalashon_folder' not in columns:          # databases made before this column existed
            db.execute("alter table lessons add column kolhalashon_folder text not null default ''")
        if 'drive_id' not in columns:
            db.execute("alter table lessons add column drive_id text not null default ''")


def now_text():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


# ── lessons ──────────────────────────────────────────────────────────────

def add_lesson(fields, skip=()):
    """skip: keys of the steps that were not chosen in the form. They start as "skipped"."""
    with connect() as db:
        cursor = db.execute(
            '''insert into lessons(created_at, day, kind, language, detail, title, note, parsha, tractate,
                                   original_name, source_bytes, fingerprint, folder, kolhalashon_folder, drive_id)
               values(?,?,?,?,?,?,?,?,?,?,?,?,'',?,?)''',
            (now_text(), fields['day'], fields['kind'], fields['language'], fields['detail'], fields['title'],
             fields['note'], fields['parsha'], fields['tractate'], fields['original_name'],
             fields['source_bytes'], fields['fingerprint'], fields.get('kolhalashon_folder', ''),
             fields.get('drive_id', '')))
        lesson_id = cursor.lastrowid
        folder = paths.lesson_folder(lesson_id, fields['day'])
        # Cancelled until its video is in the folder (actions.create), so the worker does not start too early.
        db.execute('update lessons set folder=?, cancelled=1 where id=?', (str(folder), lesson_id))
        lesson = dict(fields, id=lesson_id, folder=str(folder))
        steps = plan.build(lesson)
        for position, step in enumerate(steps):
            state = 'skipped' if step['key'] in skip else 'pending'
            db.execute('insert into steps(lesson_id, position, key, state, updated_at) values(?,?,?,?,?)',
                       (lesson_id, position, step['key'], state, time.time()))
        log(db, lesson_id, 'השיעור נקלט')
        left_out = [step['label'] for step in steps if step['key'] in skip]
        if left_out:
            log(db, lesson_id, 'לא נבחר בטופס, ולכן לא יבוצע: ' + ', '.join(left_out))
    return lesson_id


def get_lesson(lesson_id, db=None):
    if db is None:
        with connect() as db:
            return get_lesson(lesson_id, db)
    row = db.execute('select * from lessons where id=?', (lesson_id,)).fetchone()
    if not row:
        raise LookupError(f'שיעור {lesson_id} לא נמצא')
    lesson = dict(row)
    lesson['media_info'] = json.loads(lesson['media_info'])
    return lesson


def update_lesson(db, lesson_id, **fields):
    if 'media_info' in fields:
        fields['media_info'] = json.dumps(fields['media_info'], ensure_ascii=False)
    columns = ', '.join(f'{name}=?' for name in fields)
    db.execute(f'update lessons set {columns} where id=?', (*fields.values(), lesson_id))


def recent_lessons(limit=15):
    """The latest lessons, and every older one that is not finished yet."""
    with connect() as db:
        ids = [row['id'] for row in db.execute(
            '''select id from lessons where id in (select id from lessons order by id desc limit ?)
               or (cancelled=0 and files_deleted=0 and id in
                   (select lesson_id from steps where state not in ('done', 'skipped')))
               order by id desc''', (limit,))]
        return [lesson_with_steps(db, lesson_id) for lesson_id in ids]


def lessons_with_fingerprint(fingerprint):
    with connect() as db:
        return [lesson_with_steps(db, row['id']) for row in db.execute(
            'select id from lessons where fingerprint=? order by id', (fingerprint,))]


def delete_lesson(db, lesson_id):
    for table, column in (('steps', 'lesson_id'), ('events', 'lesson_id'),
                          ('codex_tasks', 'lesson_id'), ('lessons', 'id')):
        db.execute(f'delete from {table} where {column}=?', (lesson_id,))


# ── steps ────────────────────────────────────────────────────────────────

def get_steps(db, lesson_id):
    return [dict(row) for row in db.execute(
        'select * from steps where lesson_id=? order by position', (lesson_id,))]


def get_step(db, lesson_id, key):
    row = db.execute('select * from steps where lesson_id=? and key=?', (lesson_id, key)).fetchone()
    if not row:
        raise LookupError(f'השלב {key} לא קיים בשיעור {lesson_id}')
    return dict(row)


def set_step(db, lesson_id, key, **fields):
    fields['updated_at'] = time.time()
    columns = ', '.join(f'{name}=?' for name in fields)
    db.execute(f'update steps set {columns} where lesson_id=? and key=?', (*fields.values(), lesson_id, key))


def replan(db, lesson_id):
    """After the lesson details change: add new steps, drop steps that no longer apply, keep the rest."""
    lesson = get_lesson(lesson_id, db)
    existing = {step['key']: step for step in get_steps(db, lesson_id)}
    wanted = plan.build(lesson)
    # A delivery that was turned off stays off, also when the new kind of lesson has another WhatsApp group.
    states = {}
    for key, step in existing.items():
        states.setdefault(plan.same_delivery(key), set()).add(step['state'])
    for position, step in enumerate(wanted):
        if step['key'] in existing:
            db.execute('update steps set position=? where lesson_id=? and key=?', (position, lesson_id, step['key']))
        else:
            state = 'skipped' if states.get(plan.same_delivery(step['key'])) == {'skipped'} else 'pending'
            db.execute('insert into steps(lesson_id, position, key, state, updated_at) values(?,?,?,?,?)',
                       (lesson_id, position, step['key'], state, time.time()))
    for key in existing.keys() - {step['key'] for step in wanted}:
        db.execute('delete from steps where lesson_id=? and key=?', (lesson_id, key))


def delivery_started(steps):
    return any(step['key'] not in plan.HELPERS and step['state'] not in ('pending', 'skipped') for step in steps)


# ── what happens next ────────────────────────────────────────────────────

def runnable_step(lesson, steps, lane, now=None):
    """The next step of this lesson that the given lane may start, or None.

    The media lane runs only the conversion. The delivery lane runs every other step, once the
    conversion is done. The email runs last, when nothing else can move forward, so it also goes out
    when something failed.
    """
    if lesson['cancelled'] or lesson['files_deleted']:
        return None
    now = now or time.time()
    by_key = {step['key']: step for step in steps}
    convert = by_key.get('convert')
    if lane == 'media':
        return convert if convert and convert['state'] == 'pending' else None
    if any(step['state'] == 'running' for step in steps):
        return None
    converted = convert is None or convert['state'] == 'done'
    others = [step for step in steps if step['key'] not in ('convert', 'email')]
    if converted:
        for step in others:
            if step['state'] == 'pending' or (step['state'] == 'waiting' and (step['due_at'] or 0) <= now):
                return step
    if convert and convert['state'] in ('pending', 'running'):
        return None
    if any(step['state'] == 'waiting' for step in others):
        return None
    email = by_key.get('email')
    return email if email and email['state'] == 'pending' else None


def lesson_status(lesson, steps):
    """One status for the whole lesson, derived from its steps."""
    states = {step['state'] for step in steps}
    if 'running' in states:
        return 'cancelling' if lesson['cancelled'] else 'working'
    if lesson['cancelled']:
        return 'cancelled'
    if states <= {'done', 'skipped'}:
        return 'done'
    if runnable_step(lesson, steps, 'media') or runnable_step(lesson, steps, 'delivery'):
        return 'queued'
    if 'waiting' in states and not lesson['files_deleted']:
        return 'scheduled'
    return 'attention'


def lesson_with_steps(db, lesson_id):
    lesson = get_lesson(lesson_id, db)
    steps = get_steps(db, lesson_id)
    labels = {step['key']: step['label'] for step in plan.build(lesson)}
    for step in steps:
        step['label'] = labels.get(step['key'], step['key'])
    lesson['steps'] = steps
    lesson['status'] = lesson_status(lesson, steps)
    lesson['delivery_started'] = delivery_started(steps)
    lesson['events'] = [dict(row) for row in db.execute(
        'select at, text from events where lesson_id=? order by id desc limit 30', (lesson_id,))]
    return lesson


# ── event log ────────────────────────────────────────────────────────────

def log(db, lesson_id, text):
    db.execute('insert into events(lesson_id, at, text) values(?,?,?)', (lesson_id, now_text(), text))
    row = db.execute('select folder from lessons where id=?', (lesson_id,)).fetchone()
    if row and row['folder']:
        try:
            folder = Path(row['folder'])
            if folder.is_dir():
                with (folder / paths.LESSON_LOG).open('a', encoding='utf-8') as file:
                    file.write(f'{now_text()}  {text}\n')
        except OSError:
            pass
