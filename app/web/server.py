"""The local web server (http://127.0.0.1:3000). Thin layer: parses requests and calls lessons/actions.py.

Every POST must carry the header X-Shiur: 1, so another web page open in the browser cannot trigger actions.
"""

import json
import re
import shutil
import uuid
from functools import wraps
from pathlib import Path
from urllib.parse import unquote

from flask import Flask, jsonify, request, send_from_directory

from app import paths
from app.lessons import actions, calendar, database, plan
from app.lessons.schedule import opening
from app.lessons.naming import KINDS
from app.lessons.status import LESSON_STATUS, STEP_STATE
from app.settings import SETTINGS, simulation
from app.worker.importer import ImportFailed, importer

PAGE = Path(__file__).resolve().parent / 'page'
DISK_MARGIN_BYTES = 5_000_000_000      # keep this much free beyond the source and its outputs

app = Flask(__name__)
app.config['TRUSTED_HOSTS'] = ['127.0.0.1', 'localhost']
app.json.sort_keys = False             # the form shows the lesson kinds in the order of KINDS


def post_action(function):
    """POST route: checks the X-Shiur header and turns ActionRefused / LookupError into a Hebrew reply."""
    @wraps(function)
    def wrapper(*args, **kwargs):
        if request.headers.get('X-Shiur') != '1':
            return jsonify(error='הבקשה נדחתה'), 403
        try:
            return jsonify(function(*args, **kwargs) or dict(ok=True))
        except (actions.ActionRefused, ImportFailed) as refused:
            return jsonify(error=str(refused)), 409
        except LookupError as missing:
            return jsonify(error=str(missing)), 404
    return wrapper


@app.errorhandler(Exception)
def unexpected_error(error):
    from werkzeug.exceptions import HTTPException
    if isinstance(error, HTTPException):
        return error
    app.logger.exception('Unexpected error')
    return jsonify(error=f'שגיאה פנימית בשרת ({type(error).__name__}). הפרטים בקובץ data\\server.log או בחלון השרת.'), 500


# ── page and state ───────────────────────────────────────────────────────

@app.get('/')
def page():
    return send_from_directory(PAGE, 'index.html', max_age=0)


@app.get('/page/<path:name>')
def page_file(name):
    return send_from_directory(PAGE, name, max_age=0)


@app.get('/api/state')
def state():
    lessons = database.recent_lessons()
    for lesson in lessons:
        lesson['status_label'] = LESSON_STATUS[lesson['status']]
        for step in lesson['steps']:
            step['state_label'] = STEP_STATE[step['state']]
    return jsonify(
        today=calendar.describe_today(),
        opening=opening(),
        tractates=actions.TRACTATE_NAMES,
        kinds=KINDS,
        kolhalashon_folders=dict(roots=SETTINGS['kolhalashon']['language_folders'],
                                 other_defaults={language: ' › '.join(path) for language, path in
                                                 SETTINGS['kolhalashon']['other_default_folders'].items()}),
        simulation=simulation(),
        drive_import=importer.state(),
        delivery=SETTINGS['delivery'],
        camera_threshold_bytes=SETTINGS['media']['camera_threshold_bytes'],
        lessons=lessons,
    )


@app.post('/api/preview')
@post_action
def preview():
    """The steps a lesson with these details would get (shown under the form before sending)."""
    data = request.get_json(silent=True) or {}
    kind = data.get('kind') if data.get('kind') in KINDS else 'other'
    lesson = dict(kind=kind, language='yi' if kind in ('daf', 'chumash') else data.get('language', 'he'),
                  source_bytes=int(data.get('size') or 0), title=str(data.get('title') or 'שם השיעור'),
                  tractate=str(data.get('tractate') or ''), detail=str(data.get('detail') or ''),
                  original_name=str(data.get('original_name') or 'source.mp4'),
                  parsha=calendar.describe_today()['parsha'],
                  kolhalashon_folder=str(data.get('kolhalashon_folder') or ''))
    return dict(steps=[dict(key=step['key'], label=step['label']) for step in plan.build(lesson)
                       if step['key'] != 'kolhalashon_link'])       # goes together with the upload


# ── new lesson ───────────────────────────────────────────────────────────

def fingerprint(name, size, modified):
    return f'{name}|{size}|{modified}'


def precheck(form, size):
    """Everything that can be refused before the video is sent: fields, free disk space, duplicates."""
    name = str(form.get('original_name', ''))
    if not name or len(name) > 255 or any(char in name for char in '/\\\0') or not size:
        raise actions.ActionRefused('לא התקבל קובץ וידאו תקין.')
    fields = actions.validate_form(form)
    skip = actions.check_skip(fields, name, size, form.get('skip', []))
    paths.ensure_folders()
    free = shutil.disk_usage(paths.DATA).free
    needed = size * 1.5 + DISK_MARGIN_BYTES
    if free < needed:
        raise actions.ActionRefused(f'אין מספיק מקום בדיסק: פנויים {free / 1e9:.0f} GB, וצריך כ-{needed / 1e9:.0f} GB.')
    mark = fingerprint(name, size, form.get('modified'))
    return fields, name, mark, skip, actions.duplicates(mark)


@app.post('/api/lessons/check')
@post_action
def check_new_lesson():
    """Called by the form before it starts sending the video, so a refusal arrives before gigabytes are sent."""
    data = request.get_json(silent=True) or {}
    *_, duplicates = precheck(data, int(data.get('size') or 0))
    return dict(duplicates=duplicates)


@app.post('/api/lessons')
@post_action
def upload_lesson():
    """The video arrives as the raw request body; the form fields arrive in the X-Lesson header."""
    try:
        form = json.loads(unquote(request.headers.get('X-Lesson', '')))
    except ValueError:
        raise actions.ActionRefused('פרטי הטופס לא התקבלו. רעננו את הדף ונסו שוב.')
    size = request.content_length or 0
    fields, name, mark, skip, duplicates = precheck(form, size)
    if duplicates and not form.get('force'):
        raise actions.ActionRefused('הסרטון הזה כבר נקלט. יש לאשר קליטה חוזרת.')

    incoming = paths.INCOMING / f'{uuid.uuid4().hex}.part'
    try:
        with incoming.open('wb') as file:
            for block in iter(lambda: request.stream.read(4 * 1024 * 1024), b''):
                file.write(block)
        if incoming.stat().st_size != size:
            raise actions.ActionRefused('העברת הסרטון לא הושלמה. נסו שוב.')
        return dict(id=actions.create(fields, incoming, name, size, mark, skip))
    finally:
        try:
            incoming.unlink(missing_ok=True)
        except OSError:
            pass   # still locked by a scan; data/incoming is emptied when the server starts


@app.post('/api/drive/look')
@post_action
def look_in_drive():
    """The name and size of the video behind a Drive link. Takes a few seconds: Chrome opens Drive for it."""
    return importer.look(str((request.get_json(silent=True) or {}).get('link') or ''))


@app.post('/api/drive/import')
@post_action
def import_from_drive():
    """Like upload_lesson, but the video is downloaded from Drive in the background. The form follows /api/state."""
    form = request.get_json(silent=True) or {}
    drive_id, size = str(form.get('drive_id') or ''), int(form.get('size') or 0)
    if not re.fullmatch(r'[A-Za-z0-9_-]{15,}', drive_id):
        raise actions.ActionRefused('הקישור לדרייב לא תקין.')
    fields, name, mark, skip, duplicates = precheck(form, size)
    if duplicates and not form.get('force'):
        raise actions.ActionRefused('הסרטון הזה כבר נקלט. יש לאשר קליטה חוזרת.')
    importer.start(drive_id, size, fields['title'],
                   lambda file, exact: actions.create(dict(fields, drive_id=drive_id), file, name, exact, mark, skip))


@app.post('/api/drive/cancel')
@post_action
def cancel_drive_import():
    importer.cancel()


# ── lesson actions ───────────────────────────────────────────────────────

@app.post('/api/lessons/<int:lesson_id>/edit')
@post_action
def edit(lesson_id):
    actions.edit(lesson_id, request.get_json(silent=True) or {})


@app.post('/api/lessons/<int:lesson_id>/cancel')
@post_action
def cancel(lesson_id):
    actions.cancel(lesson_id)


@app.post('/api/lessons/<int:lesson_id>/resume')
@post_action
def resume(lesson_id):
    actions.resume(lesson_id)


@app.post('/api/lessons/<int:lesson_id>/restart')
@post_action
def restart(lesson_id):
    actions.restart(lesson_id)


@app.post('/api/lessons/<int:lesson_id>/delete-files')
@post_action
def delete_files(lesson_id):
    actions.delete_files(lesson_id)


@app.post('/api/lessons/<int:lesson_id>/delete')
@post_action
def delete(lesson_id):
    actions.delete_lesson(lesson_id)


@app.post('/api/lessons/<int:lesson_id>/steps/<key>/<action>')
@post_action
def step_action(lesson_id, key, action):
    if action == 'retry':
        actions.retry_step(lesson_id, key)
    elif action == 'mark-done':
        actions.mark_done(lesson_id, key, (request.get_json(silent=True) or {}).get('note', ''))
    elif action == 'skip':
        actions.skip_step(lesson_id, key)
    else:
        raise LookupError('פעולה לא מוכרת')


@app.post('/api/stop')
@post_action
def stop():
    """The stop button in the form. A lesson in the middle is cancelled and its files are deleted (Runner.stop)."""
    app.config['STOP_SERVER']()


@app.post('/api/codex/<token>')
@post_action
def codex_report(token):
    data = request.get_json(silent=True) or {}
    actions.codex_report(token, data.get('result'), str(data.get('detail', '')))
