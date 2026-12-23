"""What a person can do to a lesson from the form. Every function validates, changes the database and logs.

The web server only parses requests and calls these functions; all the rules live here.
A refused action raises ActionRefused with a Hebrew message for the form.
"""

import shutil
from pathlib import Path

from app import paths
from app.files import move_when_free
from app.lessons import calendar, database, plan, status
from app.lessons.naming import DAILY_KINDS, KINDS, clean_title, title_problem, youtube_title
from app.worker import cleanup

EDITABLE = ('title', 'detail', 'note', 'kind', 'language', 'tractate', 'kolhalashon_folder')
ROUTING_FIELDS = ('kind', 'language', 'tractate')   # change which steps exist or where files go
FILE_IN_USE = 'קובץ של השיעור פתוח בתוכנה אחרת. צריך לסגור אותה ולנסות שוב.'
TRACTATE_NAMES = [name for name, _ in calendar.TRACTATES]


class ActionRefused(Exception):
    pass


# ── new lesson ───────────────────────────────────────────────────────────

def validate_form(form):
    """Check the form fields of a new lesson and complete them with today's calendar."""
    expected = {'kind', 'language', 'detail', 'title', 'note', 'tractate', 'day', 'kolhalashon_folder'}
    if not isinstance(form, dict) or not expected <= set(form) or any(
            not isinstance(form[key], str) for key in expected):
        raise ActionRefused('פרטי הטופס חסרים או לא תקינים. רעננו את הדף ונסו שוב.')
    if any(len(form[key]) > 1000 for key in expected):
        raise ActionRefused('אחד השדות ארוך מדי (יותר מ-1,000 תווים). אפשר לקצר אותו ולנסות שוב.')
    today = calendar.describe_today()
    if form['day'] != today['day']:
        raise ActionRefused('התאריך התחלף מאז שהטופס נפתח. רעננו את הדף ובדקו את השם המוצע.')
    fields = {key: form[key].strip() for key in expected}
    fields['parsha'] = today['parsha']
    check_fields(fields)
    return fields


def check_fields(fields):
    if fields['kind'] not in KINDS:
        raise ActionRefused('סוג השיעור לא תקין.')
    if fields['kind'] in DAILY_KINDS:
        fields['language'] = 'yi'
        if not fields['detail']:
            raise ActionRefused('יש להזין דף או טווח דפים.' if fields['kind'] == 'daf' else 'יש להזין את החלק בפרשה.')
    if fields['language'] not in ('he', 'yi'):
        raise ActionRefused('שפת השיעור לא תקינה.')
    if fields['kind'] == 'sfat' and not fields['detail']:
        raise ActionRefused('יש להזין את שנת הקטע בשפת אמת (למשל תרנ"ח). היא הכותרת בקול הלשון.')
    if fields['kind'] == 'other':
        folder = plan.split_folder_path(fields['kolhalashon_folder']) or plan.default_other_folder(fields['language'])
        fields['kolhalashon_folder'] = ' › '.join(folder)
    else:
        fields['kolhalashon_folder'] = ''
    if fields['tractate'] not in TRACTATE_NAMES:
        raise ActionRefused('שם המסכת לא תקין.')
    fields['title'] = clean_title(fields['title'])
    problem = title_problem(fields['title'])
    if problem:
        raise ActionRefused(problem)
    too_long = len(youtube_title(fields['title'])) - 100
    if fields['kind'] not in DAILY_KINDS and too_long > 0:       # daily lessons do not go to YouTube
        raise ActionRefused(f'השם ארוך מדי ל-YouTube. צריך לקצר אותו ב-{too_long} תווים לפחות.')


def check_skip(fields, original_name, size, skip):
    """The steps that were turned off in the form. An unknown one means that the form showed another route."""
    if not isinstance(skip, list) or any(not isinstance(key, str) for key in skip):
        raise ActionRefused('פרטי הטופס חסרים או לא תקינים. רעננו את הדף ונסו שוב.')
    keys = {step['key'] for step in plan.build(dict(fields, original_name=original_name, source_bytes=size))}
    if not set(skip) <= keys - {'convert'}:
        raise ActionRefused('רשימת השלבים בטופס השתנתה. בדקו מה מסומן תחת "מה יקרה" ונסו שוב.')
    if 'kolhalashon' in skip and 'kolhalashon_link' in keys:
        skip = [*skip, 'kolhalashon_link']
    if keys - set(skip) <= plan.HELPERS:
        raise ActionRefused('לא סומן שום יעד. צריך להשאיר לפחות אחד מסומן תחת "מה יקרה".')
    return set(skip)


def create(fields, uploaded_file, original_name, size, fingerprint, skip=()):
    lesson_id = database.add_lesson(dict(fields, original_name=original_name, source_bytes=size,
                                         fingerprint=fingerprint), skip)
    lesson = database.get_lesson(lesson_id)
    folder = Path(lesson['folder'])
    try:
        folder.mkdir(parents=True, exist_ok=True)
        move_when_free(uploaded_file, folder / (paths.LESSON_FILES['source'] + plan.source_extension(lesson)))
    except OSError:
        with database.connect() as db:
            database.delete_lesson(db, lesson_id)
        shutil.rmtree(folder, ignore_errors=True)
        raise ActionRefused('שמירת הסרטון בתיקיית השיעור נכשלה (הקובץ נעול). נסו שוב בעוד דקה.')
    with database.connect() as db:
        database.update_lesson(db, lesson_id, cancelled=0)      # add_lesson() held it back until now
        database.log(db, lesson_id, f'קובץ המקור נשמר ({size / 1e9:.2f} GB)')
        status.refresh(db, lesson_id)
    return lesson_id


def duplicates(fingerprint):
    """Earlier lessons made from the same video. One that was cancelled before anything was sent does not count."""
    return [dict(id=lesson['id'], title=lesson['title'], status=status.LESSON_STATUS[lesson['status']],
                 created_at=lesson['created_at'],
                 sent=[step['label'] for step in lesson['steps']
                       if step['key'] not in plan.HELPERS and step['state'] in ('done', 'uncertain')]) for lesson in database.lessons_with_fingerprint(fingerprint)
            if not lesson['cancelled'] or lesson['delivery_started']]


# ── changes to an existing lesson ────────────────────────────────────────

def edit(lesson_id, changes):
    changes = {key: value.strip() for key, value in changes.items() if key in EDITABLE and isinstance(value, str)}
    with database.connect() as db:
        lesson = database.lesson_with_steps(db, lesson_id)
        updated = {key: lesson[key] for key in EDITABLE} | changes
        if updated['language'] != lesson['language'] and updated['kolhalashon_folder'] == ' › '.join(
                plan.default_other_folder(lesson['language'])):
            updated['kolhalashon_folder'] = ''          # the other language has its own default folder
        check_fields(updated)
        changed = {key: value for key, value in updated.items() if value != lesson[key]}
        if not changed:
            return
        if any(key in changed for key in ROUTING_FIELDS):
            if any(step['state'] == 'running' for step in lesson['steps']):
                raise ActionRefused('אי אפשר לשנות סוג, שפה או מסכת בזמן ששלב פועל. אפשר לבטל, לשנות ואז להמשיך.')
            if lesson['delivery_started']:
                raise ActionRefused('ההפצה כבר התחילה, ולכן אי אפשר לשנות סוג, שפה או מסכת. '
                                    'אפשר לשנות רק את השם, הפירוט וההערה.')
        database.update_lesson(db, lesson_id, **changed)
        if any(key in changed for key in ROUTING_FIELDS):
            needed_before = set(plan.media_needed(lesson))
            database.replan(db, lesson_id)
            new_lesson = database.get_lesson(lesson_id, db)
            if set(plan.media_needed(new_lesson)) - needed_before:
                # Only the missing files are produced; the existing ones are kept.
                database.set_step(db, lesson_id, 'convert', state='pending', percent=None, detail='')
        names = {'title': 'שם', 'detail': 'פירוט', 'note': 'הערה', 'kind': 'סוג', 'language': 'שפה', 'tractate': 'מסכת',
                 'kolhalashon_folder': 'תיקייה בקול הלשון'}
        database.log(db, lesson_id, 'שונו הפרטים: ' + ', '.join(f'{names[key]} → {value}' for key, value in changed.items()))
        status.refresh(db, lesson_id)


def cancel(lesson_id):
    with database.connect() as db:
        lesson = database.get_lesson(lesson_id, db)
        if lesson['cancelled']:
            return
        database.update_lesson(db, lesson_id, cancelled=1)
        database.log(db, lesson_id, 'בוטל לבקשת המשתמש')
        status.refresh(db, lesson_id)


def resume(lesson_id):
    with database.connect() as db:
        if database.get_lesson(lesson_id, db)['files_deleted']:
            raise ActionRefused('קובצי השיעור כבר נמחקו, ולכן אי אפשר להמשיך. אפשר לקלוט את הסרטון מחדש.')
        database.update_lesson(db, lesson_id, cancelled=0)
        database.log(db, lesson_id, 'הטיפול חודש')
        status.refresh(db, lesson_id)


def restart(lesson_id):
    """Run a stopped lesson again from the first step, as if it had just been submitted. Steps that were already
    done run again too: the form warns about it first. Converted files that are ready are not converted again.
    Skipped steps stay skipped: they were turned off by a person, and must not go out by surprise."""
    with database.connect() as db:
        lesson = database.lesson_with_steps(db, lesson_id)
        if lesson['files_deleted']:
            raise ActionRefused('קובצי השיעור כבר נמחקו. אפשר לקלוט את הסרטון מחדש.')
        if lesson['status'] not in ('cancelled', 'attention'):
            raise ActionRefused('אפשר להתחיל מחדש רק שיעור שבוטל או שנעצר. קודם צריך לבטל אותו.')
        for step in lesson['steps']:
            if step['state'] != 'skipped':
                database.set_step(db, lesson_id, step['key'], state='pending', percent=None, detail='', receipt='',
                                  attempts=0, due_at=None)
        database.update_lesson(db, lesson_id, cancelled=0)
        database.log(db, lesson_id, 'השיעור הותחל מחדש מההתחלה')
        status.refresh(db, lesson_id)


def look_for_link_again(db, lesson_id, key):
    """Kol HaLashon was uploaded (again, or by hand) after all: its link has to be found now."""
    steps = {step['key']: step for step in database.get_steps(db, lesson_id)}
    if key == 'kolhalashon' and steps.get('kolhalashon_link', {}).get('state') in ('done', 'failed'):
        database.set_step(db, lesson_id, 'kolhalashon_link', state='pending', percent=None, detail='', receipt='', due_at=None)


def retry_step(lesson_id, key):
    with database.connect() as db:
        lesson = database.get_lesson(lesson_id, db)
        step = database.get_step(db, lesson_id, key)
        if lesson['files_deleted']:
            raise ActionRefused('קובצי השיעור כבר נמחקו. אפשר לקלוט את הסרטון מחדש.')
        if step['state'] not in ('failed', 'uncertain', 'skipped', 'waiting'):
            raise ActionRefused('אפשר לנסות שוב רק שלב שנכשל, דולג, ממתין או שלא ברור אם בוצע.')
        database.set_step(db, lesson_id, key, state='pending', percent=None, detail='', due_at=None, attempts=0)
        look_for_link_again(db, lesson_id, key)
        if key != 'email':
            email = database.get_step(db, lesson_id, 'email')
            if email['state'] in ('done', 'failed'):
                # A new attempt deserves a new summary email at the end.
                database.set_step(db, lesson_id, 'email', state='pending', percent=None, detail='')
        database.update_lesson(db, lesson_id, cancelled=0)
        database.log(db, lesson_id, f'ניסיון חוזר: {label(lesson, key)}')
        status.refresh(db, lesson_id)


def mark_done(lesson_id, key, note):
    with database.connect() as db:
        lesson = database.get_lesson(lesson_id, db)
        step = database.get_step(db, lesson_id, key)
        if key == 'convert' or step['state'] not in ('failed', 'uncertain', 'waiting', 'pending'):
            raise ActionRefused('אי אפשר לסמן את השלב הזה כבוצע.')
        receipt = 'סומן ידנית כבוצע' + (f': {note.strip()}' if note and note.strip() else '')
        database.set_step(db, lesson_id, key, state='done', percent=100, detail='', receipt=receipt, due_at=None)
        look_for_link_again(db, lesson_id, key)
        database.log(db, lesson_id, f'{label(lesson, key)} — {receipt}')
        status.refresh(db, lesson_id)


def skip_step(lesson_id, key):
    with database.connect() as db:
        lesson = database.get_lesson(lesson_id, db)
        step = database.get_step(db, lesson_id, key)
        if key == 'convert' or step['state'] not in ('failed', 'uncertain', 'waiting', 'pending'):
            raise ActionRefused('אי אפשר לדלג על השלב הזה.')
        database.set_step(db, lesson_id, key, state='skipped', percent=None, detail='', due_at=None)
        database.log(db, lesson_id, f'דילוג: {label(lesson, key)}')
        status.refresh(db, lesson_id)


def delete_files(lesson_id):
    with database.connect() as db:
        lesson = database.lesson_with_steps(db, lesson_id)
        refuse_while_running(lesson)
        try:
            cleanup.delete_media(lesson['folder'])
        except OSError:
            raise ActionRefused(FILE_IN_USE)
        database.update_lesson(db, lesson_id, files_deleted=1)
        database.log(db, lesson_id, 'קובצי הווידאו נמחקו ידנית')


def delete_lesson(lesson_id):
    with database.connect() as db:
        lesson = database.lesson_with_steps(db, lesson_id)
        refuse_while_running(lesson)
        folder = Path(lesson['folder']).resolve()
        if folder.parent == paths.LESSONS.resolve() and folder.is_dir():
            # Renaming fails as a whole when any file inside is open, so nothing is ever half deleted.
            doomed = folder.with_name(folder.name + '-deleted')
            try:
                folder.rename(doomed)
            except OSError:
                raise ActionRefused(FILE_IN_USE)
            shutil.rmtree(doomed, ignore_errors=True)
        database.delete_lesson(db, lesson_id)


def codex_report(token, result, detail):
    if result not in ('done', 'failed', 'not_found_yet'):
        raise ActionRefused('תוצאה לא מוכרת')
    with database.connect() as db:
        updated = db.execute('update codex_tasks set result=?, detail=? where token=? and result is null',
                             (result, detail[:2000], token)).rowcount
    if not updated:
        raise ActionRefused('המשימה לא קיימת או שכבר דווחה')


def refuse_while_running(lesson):
    if any(step['state'] == 'running' for step in lesson['steps']):
        raise ActionRefused('שלב פועל כרגע. יש לבטל ולחכות שייעצר.')


def label(lesson, key):
    step = plan.find(lesson, key)
    return step['label'] if step else key
