"""Google Drive upload step with a fixed browser script (Playwright), in the publishing Chrome.

Why not the API: Google lets an API project stay connected for more than 7 days only after it is "published",
and that needs a web site and a review. The publishing Chrome is already logged in to Drive.

The step: open the target folder -> make sure the file is not there yet (so running the step again never uploads
a second copy) -> "new" -> "file upload" -> choose the file -> wait until it is in the folder's list with its full size.
The original of a lesson that was imported from Drive is not uploaded: it is copied inside Drive (Ctrl+C, Ctrl+V) and
renamed. That takes seconds. Whatever goes wrong before the copy is made, the file is uploaded as usual.

The texts below are in Hebrew and English. When Drive changes, this is the place to fix.
Check without uploading:  python -m app try-step <lesson id> drive_lesson   (or drive_archive)
"""

import re
import time
from urllib.parse import quote

from app.connections import browser
from app.lessons import calendar, plan
from app.lessons.naming import KINDS
from app.settings import SETTINGS
from app.steps.common import StepFailed, StepUncertain, log_error

DRIVE = 'https://drive.google.com/'
ITEM = '[role="row"][data-id], [role="gridcell"][data-id], tr[data-id], div[data-id]'
NEW_BUTTON = re.compile(r'^\s*(חדש|New)\s*$')
UPLOAD_ITEM = re.compile(r'^\s*(העלאת קבצים|העלאת קובץ|File upload)')
FOLDER_TYPE = re.compile(r'^(תיקייה|תיקיה|Folder|Shared folder)')
UPLOAD_TIMEOUT_SECONDS = 6 * 60 * 60   # the archive copies are very large
UNITS = {'B': 0, 'KB': 1, 'MB': 2, 'GB': 3, 'TB': 4}

# Runs in the page: [{id, labels, size}] for every item shown. A label is the item's name followed by its type,
# for example "שפת אמת תיקייה משותפת" or "שיעור.mp4 וידאו".
READ_ITEMS = """rows => rows.map(row => {
  const labels = [...row.querySelectorAll('[data-tooltip], [aria-label]')]
    .flatMap(e => [e.getAttribute('data-tooltip'), e.getAttribute('aria-label')]).filter(Boolean);
  const size = labels.map(l => l.match(/^(?:גודל|Size):\\s*([\\d.,]+)\\s*([KMGT]?B)/)).find(Boolean);
  return { id: row.getAttribute('data-id'), labels: labels.slice(0, 4), size: size ? [size[1], size[2]] : null };
})"""

# Runs in the page: the percentage Drive shows for the running upload, or null.
UPLOAD_PERCENT = """() => {
  for (const e of document.querySelectorAll('[role="progressbar"], [aria-label*="%"]')) {
    if (!e.getClientRects().length) continue;
    const now = e.getAttribute('aria-valuenow') || ((e.getAttribute('aria-label') || '').match(/(\\d{1,3})\\s*%/) || [])[1];
    if (now) return Math.round(Number(now));
  }
  return null;
}"""


# Runs in the page: the text of Drive's upload window ("uploading 1 item ...", "1 upload complete"), or ''.
UPLOAD_PANEL = """() => [...document.querySelectorAll('[role="dialog"]')].filter(e => e.getClientRects().length)
  .map(e => e.innerText).filter(t => /העלא|מעלה|upload/i.test(t)).join(' ')"""
NO_RESULTS = re.compile(r'אין לך תיקיות או קבצים שתואמים|No results|None of your files or folders matched', re.I)
UPLOAD_COMPLETE = re.compile(r'הושלמה|הושלמו|uploads? complete', re.I)
UPLOAD_FAILED = re.compile(r'נכשל|לא ניתן להעלות|אין מספיק (נפח|מקום)|failed|unable to upload|out of storage', re.I)
UPLOAD_STUCK_SECONDS = 20 * 60         # nothing moved in the upload window for this long: stop waiting


# Runs in the page: the short messages Drive shows ("copied to clipboard", "creating ...", "created").
MESSAGES = """() => [...document.querySelectorAll('[role=alert], [aria-live], [role=status]')]
  .filter(e => e.getClientRects().length).map(e => e.innerText).join(' ')"""
COPIED = re.compile(r'הועתקו? ללוח|copied to clipboard', re.I)
COPY_FAILED = re.compile(r'נכשל|לא ניתן|אי אפשר|אין מספיק|failed|unable|can.t|couldn.t|out of storage', re.I)
COPY_SECONDS = 10 * 60


def plain(text):
    """One space between words, without the direction marks Google adds."""
    return ' '.join(re.sub('[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', text or '').split())


# ── Reading a folder ──────────────────────────────────────────────────────────────────────────

def folder_url(folder_id):
    return f'{DRIVE}drive/folders/{folder_id}'


def read_items(page):
    found = {}
    for item in page.locator(ITEM).evaluate_all(READ_ITEMS):
        found.setdefault(item['id'], item)
    return list(found.values())


def wait_for_items(page, seconds=25, empty_after=8):
    """The list arrives a moment after the page: wait until the number of items stops changing."""
    started, last, steady_since = time.monotonic(), -1, time.monotonic()
    while time.monotonic() - started < seconds:
        count = len(read_items(page))
        if count != last:
            last, steady_since = count, time.monotonic()
        elif time.monotonic() - steady_since >= (1.5 if count else empty_after):
            break
        time.sleep(0.5)
    return read_items(page)


def new_button(page):
    return page.locator('button:visible').filter(has_text=NEW_BUTTON).first


def open_folder(page, folder_id):
    browser.navigate(page, folder_url(folder_id), DRIVE)
    if not browser.wait_for_url(page, folder_url(folder_id), seconds=30):
        raise StepFailed('תיקיית היעד ב-Drive לא נפתחה. צריך לוודא שפרופיל ההפצה מחובר ל-Google ושיש לו גישה אליה.')
    try:
        new_button(page).wait_for(timeout=30000)
    except Exception as error:
        raise StepFailed('תיקיית היעד ב-Drive לא נטענה, או שאין אליה גישה מפרופיל ההפצה.') from error
    return wait_for_items(page)


def open_root(session, folder_id):
    page = browser.tab(session, DRIVE, folder_url(folder_id))
    return page, open_folder(page, folder_id)


def is_named(item, name, folder):
    """The label must be exactly the name, alone or followed by the type (a folder must also say it is a folder)."""
    name = plain(name)
    for label in map(plain, item['labels']):
        kind = label[len(name):].strip()
        if label.startswith(name + ' ') and (FOLDER_TYPE.match(kind) if folder else '.' not in kind):
            return True
        if label == name and not folder:
            return True
    return False


def open_path(page, items, path):
    """'a/b' under the open folder: open b. Every level must exist exactly once. Returns (folder id, items)."""
    folder_id = None
    for part in (part.strip() for part in path.split('/')):
        if not part:
            continue
        found = [item for item in items if is_named(item, part, folder=True)]
        if len(found) != 1:
            raise StepFailed(f'ב-Drive לא נמצאה תיקייה אחת בשם "{part}" (נמצאו {len(found)}). '
                             'יש ליצור אותה ב-Drive, או לתקן את drive בקובץ settings.toml.')
        folder_id = found[0]['id']
        items = open_folder(page, folder_id)
    return folder_id, items


# ── Is the file already there? ────────────────────────────────────────────────────────────────

def same_size(item, size):
    """Drive shows a rounded size (1.12GB). True / False, or None when it shows no size."""
    if not item['size']:
        return None
    digits, unit = item['size'][0].replace(',', ''), 1024 ** UNITS[item['size'][1]]
    decimals = len(digits.partition('.')[2])
    # Not looser than the last digit shown: daily lessons are all encoded to about the same size.
    return abs(float(digits) * unit - size) <= unit / 10 ** decimals


def search_folder(page, folder_id, name):
    """Long folders show only their first items, so ask Drive's search too."""
    query = quote(f'parent:{folder_id} title:"{name}"')
    browser.navigate(page, f'{DRIVE}drive/search?q={query}', f'{DRIVE}drive/search')
    # "No results" must be Drive's answer, not a page that is still loading: a miss here means a second upload.
    deadline = time.monotonic() + 60
    while not read_items(page):
        if page.get_by_text(NO_RESULTS).filter(visible=True).count():
            return []
        if time.monotonic() > deadline:
            raise StepFailed('החיפוש ב-Drive לא נטען, ולכן לא ברור אם הקובץ כבר שם. לא הועלה כלום.')
        time.sleep(0.5)
    return [item for item in wait_for_items(page) if is_named(item, name, folder=False)]


def find_existing(page, folder_id, items, name):
    found = [item for item in items if is_named(item, name, folder=False)]
    if not found:
        found = search_folder(page, folder_id, name)
        open_folder(page, folder_id)
    return found


def link(item):
    return f'{DRIVE}file/d/{item["id"]}/view'


# ── Upload ────────────────────────────────────────────────────────────────────────────────────

def choose_file(page, path):
    new_button(page).click()
    with page.expect_file_chooser(timeout=15000) as chooser:
        page.locator('[role="menuitem"]:visible').filter(has_text=UPLOAD_ITEM).first.click()
    chooser.value.set_files(str(path))


def wait_for_upload(context, page, folder_id, name, size):
    """The file joins the folder's list only when all of it has arrived. Closing the tab earlier would cut it off."""
    deadline, last, moved = time.monotonic() + UPLOAD_TIMEOUT_SECONDS, None, time.monotonic()
    while time.monotonic() < deadline:
        percent, panel = page.evaluate(UPLOAD_PERCENT), page.evaluate(UPLOAD_PANEL)
        if UPLOAD_FAILED.search(panel):
            raise StepFailed(f'Drive לא קיבל את "{name}": {plain(panel)[:200]}')
        if (percent, panel) != last:
            last, moved = (percent, panel), time.monotonic()
            if percent is not None:
                context.report(min(percent, 100), f'מעלה ל-Drive · {name}')
        for item in read_items(page):
            if is_named(item, name, folder=False) and same_size(item, size):
                return item
        still = time.monotonic() - moved
        if UPLOAD_COMPLETE.search(panel) and still > 60:
            break                        # arrived, but a long folder does not show it: the caller asks the search
        if still > UPLOAD_STUCK_SECONDS:
            break
        time.sleep(3)
    if UPLOAD_COMPLETE.search(page.evaluate(UPLOAD_PANEL)):
        for item in search_folder(page, folder_id, name):
            if same_size(item, size) is not False:      # the search shows no sizes; before the upload it had no such name
                return item
    raise StepUncertain(f'ההעלאה של "{name}" ל-Drive לא אושרה בזמן. צריך לבדוק בתיקייה אם הקובץ הגיע.')


# ── Copy inside Drive ─────────────────────────────────────────────────────────────────────────

def is_copy_of(item, original, size):
    """Drive names it "עותק של <name>" / "Copy of <name>"."""
    stem = plain(original).rpartition('.')[0]
    return same_size(item, size) and any(stem in plain(label) and not plain(label).startswith(stem) for label in item['labels'])


def copy_to_clipboard(page, drive_id, original):
    """Select the original where Drive's search shows it, and press Ctrl+C. False when that did not work."""
    query = quote('title:"{}"'.format(original.replace('"', ' ')))
    browser.navigate(page, f'{DRIVE}drive/search?q={query}', f'{DRIVE}drive/search')
    wait_for_items(page, empty_after=15)
    row = page.locator(f'[data-id="{drive_id}"]:visible').first
    if not row.count():
        return False
    row.click()
    time.sleep(1)
    page.keyboard.press('Control+c')
    for _ in range(20):
        if COPIED.search(page.evaluate(MESSAGES)):
            return True
        time.sleep(0.5)
    return False


def paste(page, folder_id, original, size):
    """Ctrl+V in the open target folder. Returns the new item, or None when Drive said that it could not copy."""
    before = {item['id'] for item in read_items(page)}
    page.keyboard.press('Control+v')
    deadline = time.monotonic() + COPY_SECONDS
    while time.monotonic() < deadline:
        time.sleep(1)
        for item in read_items(page):
            if item['id'] not in before and is_copy_of(item, original, size):
                return item
        if COPY_FAILED.search(page.evaluate(MESSAGES)):
            return None
    raise StepUncertain(f'העתקת המקור בתוך Drive לא אושרה בזמן. צריך לבדוק בתיקייה: {folder_url(folder_id)}')


def rename(page, item, name):
    row = page.locator(f'[data-id="{item["id"]}"]:visible').first
    try:
        row.click()
        time.sleep(1)
        page.keyboard.press('Control+Alt+e')
        field = page.locator('[role="dialog"] input:visible, [role="alertdialog"] input:visible').first
        field.wait_for(timeout=15000)
        field.fill(name)
        field.press('Enter')
        for _ in range(30):
            time.sleep(1)
            for now in read_items(page):
                if now['id'] == item['id'] and is_named(now, name, folder=False):
                    return now
        problem = None
    except Exception as error:
        problem = error
    raise StepFailed(f'המקור הועתק ב-Drive, אבל השם שלו לא שונה ל-"{name}". אפשר לנסות שוב: '
                     f'לא ייווצר עותק נוסף. {link(item)}') from problem


def copy_inside(context, page, folder_id, items, name, size):
    """The original of a lesson that came from Drive, copied into the target folder. None: upload it instead."""
    drive_id, original = context.lesson.get('drive_id'), context.lesson['original_name']
    if context.params['file'] != 'source' or not drive_id:
        return None
    if context.attempts > 1:                # the previous attempt may have stopped between the copy and its name
        waiting = [item for item in items if is_copy_of(item, original, size)]
        if waiting:
            return rename(page, waiting[0], name)
    context.report(None, f'מעתיק את המקור בתוך Drive · {name}')
    try:
        ready = copy_to_clipboard(page, drive_id, original)
    except Exception as error:
        log_error(f'copy inside Drive: {type(error).__name__}: {error}')
        ready = False
    open_folder(page, folder_id)
    copied = paste(page, folder_id, original, size) if ready else None
    if not copied:
        log_error('copy inside Drive did not work; uploading instead')
        open_folder(page, folder_id)
        return None
    return rename(page, copied, name)


def run(context):
    params = context.params
    name = params['name']
    with browser.session() as session:
        context.report(None, 'פותח את Drive')
        page, items = open_root(session, params['folder_id'])
        inner_id, items = open_path(page, items, params['path']) if params['path'].strip('/ ') else (None, items)
        folder_id = inner_id or params['folder_id']

        path = context.file(params['file'])
        size = path.stat().st_size
        existing = find_existing(page, folder_id, items, name)
        same = [item for item in existing if same_size(item, size)]
        # Only a repeated attempt may take the file as its own. On the first one it is something else with this name:
        # an earlier recording that was corrected, or last year's lesson.
        if same and context.attempts <= 1 and not context.dry_run:
            raise StepFailed(f'ב-Drive כבר יש קובץ בשם "{name}" ובאותו גודל: {link(same[0])} — לא הועלה עותק נוסף. '
                             'אם זה השיעור הזה, יש ללחוץ "בוצע ידנית". אם זו הקלטה אחרת, יש להסיר אותה מהתיקייה '
                             'ואז לנסות שוב.')
        if same:
            return f'כבר קיים ב-Drive, לא הועלה שוב · {link(same[0])}'
        if existing:
            raise StepFailed(f'ב-Drive כבר יש קובץ בשם "{name}", בגודל אחר או בלי גודל מוצג. '
                             f'לא הועלה עותק נוסף. יש לבדוק ידנית: {link(existing[0])}')
        if context.dry_run:
            return f'בדיקה בלבד: התיקייה נפתחה והקובץ עוד לא שם, לא הועלה כלום · "{name}"'

        copied = copy_inside(context, page, folder_id, items, name, size)
        if copied:
            return f'"{name}" · {size / 1e6:,.0f} מ״ב, הועתק בתוך Drive · {link(copied)}'
        with context.file_named(params['file'], name) as named:
            context.report(0, f'מעלה ל-Drive · {name}')
            choose_file(page, named)
            uploaded = wait_for_upload(context, page, folder_id, name, size)
    return f'"{name}" · {size / 1e6:,.0f} מ״ב · {link(uploaded)}'


def describe():
    """For "check": the two target folders open, and the sub-folders that settings.toml names exist."""
    drive, lines = SETTINGS['drive'], []
    with browser.session() as session:
        for label, key in (('הארכיון', 'archive_folder_id'), ('השיעורים', 'lessons_folder_id')):
            page, items = open_root(session, drive[key])
            lines.append(f'תיקיית {label} נפתחה ("{plain(page.title()).rsplit(" – ", 1)[0]}")')
        tractate = calendar.describe_today()['tractate']       # the Daf Yomi folder is checked for today's tractate
        for kind, label in KINDS.items():
            first = plan.drive_lesson_folder(dict(kind=kind, tractate=tractate)).split('/')[0].strip()
            if not first:
                lines.append(f'{label}: ישירות בתיקיית השיעורים')
            elif any(is_named(item, first, folder=True) for item in items):
                lines.append(f'{label}: התיקייה "{first}" נמצאה')
            else:
                lines.append(f'{label}: ⚠ התיקייה "{first}" לא נמצאה בתיקיית השיעורים')
    return lines
