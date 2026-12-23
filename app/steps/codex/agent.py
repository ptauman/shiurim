"""The Codex alternative for the WhatsApp and Kol HaLashon steps: one short, focused instruction per step.

settings.codex.launch:
  exec    - a fresh "codex exec" process per step. No context piles up from lesson to lesson, the answer comes
            back as structured JSON, and cancelling the lesson kills the process.
  desktop - queue the instruction into a fixed Codex Desktop conversation (like the old system). Codex reports
            back with report.py (next to this file). This mode cannot be stopped from the form once Codex has started.

The instruction templates are whatsapp.md and kolhalashon.md, next to this file.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from app import paths
from app.lessons import database, naming, plan
from app.lessons.calendar import hebrew_date
from app.settings import SETTINGS
from app.steps.common import StepFailed, StepUncertain, TryLater

TEMPLATES = Path(__file__).resolve().parent
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
RESULT_SCHEMA = {
    'type': 'object',
    'properties': {
        'result': {'type': 'string', 'enum': ['done', 'failed', 'not_found_yet']},
        'receipt': {'type': 'string', 'description': 'What was verified, or why it failed. Hebrew, one or two lines.'},
    },
    'required': ['result', 'receipt'],
    'additionalProperties': False,
}


def codex_executable():
    configured = SETTINGS['codex']['executable']
    if configured and Path(configured).is_file():
        return configured
    found = shutil.which('codex.exe') or shutil.which('codex')
    if found:
        return found
    versions = sorted((Path(os.environ.get('LOCALAPPDATA', '')) / 'OpenAI' / 'Codex' / 'bin').glob('*/codex.exe'),
                      key=lambda path: path.stat().st_mtime)
    if not versions:
        raise StepFailed('Codex לא נמצא במחשב. אפשר לציין את מיקומו ב-settings.toml תחת codex.executable.')
    return str(versions[-1])


# ── the instruction ──────────────────────────────────────────────────────

def whatsapp_instruction(context, file_path):
    params = context.params
    audio = params['file'] == 'audio'
    return dict(
        group=params['group'], file_path=file_path,
        attach_as='כפריט "שמע" (Audio), בלי כיתוב' if audio else 'כ"מסמך" (Document), כדי שיישלח בלי דחיסה',
        caption_text='בלי כיתוב' if audio else f'«{params["caption"]}»',
    )


def kolhalashon_instruction(context, file_path):
    lesson, values = context.lesson, naming.kolhalashon_values(context.lesson)
    folder = ' › '.join(plan.kolhalashon_folder(lesson))
    if context.params['mode'] == 'upload':
        details = (f'- תיקייה: {folder}. בה: "העלאת שיעור חדש" ואז "שיעור מוקלט".\n- שם השיעור: «{values["title"]}»\n'
                   f'- סיווג: פרשה «{lesson["parsha"]}», ספר «שפת אמת» (בשפת אמת). הרב נבחר אוטומטית.\n'
                   f'- "המשך להעלאת הקובץ", ואז הקובץ: {file_path}')
        return dict(task_title='להעלות שיעור מוקלט חדש לקול הלשון', task_details=details)
    seconds = lesson['media_info'].get('seconds')
    length = f'{int(seconds // 60)}:{int(seconds % 60):02d}' if seconds else 'לא ידוע'
    changes = [f'- {name}: «{value}»' for name, value in (
        ('כותרת', values.get('title')), ('קטגוריית דף', values.get('page')),
        ('פרשה בשדות הסיווג', values.get('parsha') if lesson['kind'] == 'sfat' else None)) if value]
    details = (f'- תיקייה: {folder}\n'
               f'- לזהות רשומה אחת בלבד: תאריך הגשה {lesson["day"]} (ברשימה מופיע כ-«{hebrew_date(lesson["day"])}»), '
               f'אורך בערך {length}.\n'
               f'- אם עדיין אין רשומה כזו: לא לשנות כלום ולהחזיר not_found_yet.\n'
               '- לשנות רק את:\n' + ('\n'.join(changes) or '- (אין שינוי בכותרת)'))
    return dict(task_title='לעדכן שם וקטגוריות של שיעור קיים בקול הלשון', task_details=details)


def build_prompt(context, file_path, result_instructions):
    action = context.step['action']
    fields = (whatsapp_instruction if action == 'whatsapp' else kolhalashon_instruction)(context, file_path)
    fields.update(
        chrome_profile=SETTINGS['codex']['chrome_profile'],
        explorer_url=SETTINGS['kolhalashon']['explorer_url'],
        rav_name=SETTINGS['kolhalashon']['rav_name'],
        dry_run_text='- בדיקה בלבד: לבצע הכל חוץ מהלחיצה האחרונה על שליחה/שמירה.' if context.dry_run else '',
        result_instructions=result_instructions,
    )
    return (TEMPLATES / f'{action}.md').read_text(encoding='utf-8').format(**fields)


# ── running Codex ────────────────────────────────────────────────────────

def run(context):
    params = context.params
    file_role = params.get('file')
    task_folder = paths.CODEX_TASKS / f'{context.lesson["id"]:03d}-{context.step["key"]}-{context.attempts}'
    task_folder.mkdir(parents=True, exist_ok=True)
    if context.step['action'] == 'whatsapp':
        name = context.lesson['title'] + ('.mp3' if file_role == 'audio' else '.mp4')
        with context.file_named(file_role, name) as path:
            outcome = launch(context, task_folder, str(path))
    else:
        path = context.file(file_role) if params['mode'] == 'upload' else None
        outcome = launch(context, task_folder, str(path) if path else '')
    result, receipt = outcome['result'], outcome['receipt'].strip()
    if result == 'done':
        return 'Codex · ' + receipt
    if result == 'not_found_yet' and context.attempts <= 1:
        raise TryLater('לפי Codex הרשומה עוד לא מופיעה בקול הלשון.',
                       SETTINGS['kolhalashon']['missing_record_retry_minutes'])
    raise StepFailed('Codex: ' + receipt)


def launch(context, task_folder, file_path):
    if SETTINGS['codex']['launch'] == 'desktop':
        return run_in_desktop(context, task_folder, file_path)
    return run_exec(context, task_folder, file_path)


def run_exec(context, task_folder, file_path):
    schema = task_folder / 'result-schema.json'
    schema.write_text(json.dumps(RESULT_SCHEMA), encoding='utf-8')
    answer = task_folder / 'result.json'
    answer.unlink(missing_ok=True)
    prompt = build_prompt(context, file_path,
                          'בסיום: התשובה הסופית היא JSON לפי הסכמה: result (done / failed / not_found_yet) '
                          'ו-receipt (מה אומת, או למה נכשל).')
    (task_folder / 'prompt.md').write_text(prompt, encoding='utf-8')
    command = [codex_executable(), 'exec', '--skip-git-repo-check', '--cd', str(task_folder),
               '--output-schema', str(schema), '-o', str(answer), *SETTINGS['codex']['exec_arguments'], '-']
    context.report(None, 'Codex מבצע את השלב')
    # Codex's own output goes to the lesson log (our stderr); our stdout is the protocol with the runner.
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=sys.stderr, stderr=sys.stderr,
                               creationflags=NO_WINDOW, text=True, encoding='utf-8')
    process.stdin.write(prompt)
    process.stdin.close()
    try:
        process.wait(timeout=SETTINGS['codex']['timeout_minutes'] * 60)
    except subprocess.TimeoutExpired:
        process.kill()
        raise StepUncertain('Codex לא סיים בזמן. ייתכן שחלק מהפעולה בוצע: צריך לבדוק באתר.')
    try:
        return json.loads(answer.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise StepUncertain(f'Codex הסתיים (קוד {process.returncode}) בלי תשובה מסודרת. '
                            'צריך לבדוק באתר. פרטים ביומן השיעור.')


def run_in_desktop(context, task_folder, file_path):
    token = uuid.uuid4().hex
    with database.connect() as db:
        db.execute('insert into codex_tasks(token, lesson_id, step, created_at) values(?,?,?,?)',
                   (token, context.lesson['id'], context.step['key'], time.time()))
    report = f'"{sys.executable}" "{TEMPLATES / "report.py"}" {token}'
    prompt = build_prompt(context, file_path,
                          f'בסיום: להריץ בדיוק אחת מהפקודות, עם הסבר קצר במקום הטקסט:\n'
                          f'{report} done "מה אומת"\n{report} failed "למה נכשל"\n{report} not_found_yet "הסבר"')
    (task_folder / 'prompt.md').write_text(prompt, encoding='utf-8')
    open_desktop_app()
    queued = subprocess.run([codex_executable(), 'queue', '--thread', SETTINGS['codex']['desktop_thread'],
                             '--message', prompt, '--resume'], capture_output=True, timeout=60,
                            creationflags=NO_WINDOW)
    if queued.returncode:
        raise StepFailed('לא ניתן למסור את ההוראה לשיחת Codex. '
                         + queued.stderr.decode('utf-8', 'replace')[-300:])
    context.report(None, 'ההוראה נמסרה ל-Codex. ממתין לדיווח')
    deadline = time.time() + SETTINGS['codex']['timeout_minutes'] * 60
    while time.time() < deadline:
        with database.connect() as db:
            row = db.execute('select result, detail from codex_tasks where token=?', (token,)).fetchone()
        if row and row['result']:
            return dict(result=row['result'], receipt=row['detail'] or '')
        time.sleep(3)
    raise StepUncertain('Codex לא דיווח בזמן. צריך לבדוק בשיחה ובאתר.')


def open_desktop_app():
    lookup = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                             "(Get-StartApps | Where-Object AppID -like 'OpenAI.Codex_*!*' | Select-Object -First 1).AppID"],
                            capture_output=True, timeout=45, creationflags=NO_WINDOW)
    app_id = lookup.stdout.decode('ascii', 'ignore').strip()
    if not re.fullmatch(r'OpenAI\.Codex_\w+![\w.\-]+', app_id):
        raise StepFailed('אפליקציית Codex לא נמצאה בחשבון Windows הזה.')
    subprocess.Popen(['explorer.exe', 'shell:AppsFolder\\' + app_id])
    time.sleep(5)
