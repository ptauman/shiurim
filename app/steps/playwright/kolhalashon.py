"""Kol HaLashon step with a fixed browser script (Playwright), in the publishing Chrome.

Two modes (decided in lessons/plan.py):
  edit   - the lesson is already on the site (the phone line records it by itself). In the folder explorer, open
           the kind's folder, find the single record of the submission date with the lesson's length, open
           "עריכת קטגוריות" and set the title / categories:
               daf     - title: the page range (only when it is a range); category "דף": the first page
               chumash - title: the detail (e.g. "רביעי"); the categories are already right
               sfat    - title: the lesson's title; category "פרשה": the parsha
           If today's record is not there yet: try again once, after kolhalashon.missing_record_retry_minutes.
  upload - in the kind's upload folder: "העלאת שיעור חדש" -> "שיעור מוקלט" -> title and categories (parsha, and the
           book "ספר שפת אמת" for Sfat Emet) -> "המשך להעלאת הקובץ" -> an upload frame from vault.kolhalashon.com
           opens inside the form: choose the file -> "המשך" -> it shows "NN% עלו" -> the form says
           "השיעור נקלט בהצלחה". (A new lesson is hidden from the folder list for a few minutes while it is processed.)

The site is an old ASP.NET page; the element ids below come from it (mapped on 22.12.2026).
Every id and text is in the dictionaries below: when the site changes, this is the place to fix.
Check without saving:  python -m app try-step <lesson id> kolhalashon
"""

import re
import time

from app.connections import browser
from app.lessons import naming, plan
from app.lessons.calendar import hebrew_date
from app.settings import SETTINGS
from app.steps.common import StepFailed, StepUncertain, TryLater
from app.steps.playwright.kolhalashon_link import link

SITE_PREFIX = 'https://www.kolhalashon.com/'
LOGIN_PAGE = '/Membership/KhlLogin.aspx'
LENGTH_TOLERANCE_SECONDS = 180       # the phone recording and the uploaded file may differ a little at the ends

LOGIN = {
    'user': '#ctl00_TopInternalPage_c_UserName',
    'password': '#ctl00_TopInternalPage_c_Password',
    'remember_me': '#ctl00_TopInternalPage_RememberMe',
    'submit': '#ctl00_TopInternalPage_c_Login',
}
EXPLORER = {
    'tree_folder': 'td[onclick^="FillFolderDisplay"]',               # the folder tree on the right: one click
    'folder_box': 'td[onclick^="ClickFolderInFolderContainer"]',     # sub-folders in the main area: double click
    'record_row': 'tr[onclick^="ActivateShiurOptions"]',             # one row per lesson: number, title, date, length
    'toolbar_action': 'li[id^="ctl00_TopInternalPage_c_"]',          # its onclick names the open folder's id
    'edit_categories': '#ctl00_TopInternalPage_c_EditCats',          # enabled once a row is selected
    'new_lesson': '#ctl00_TopInternalPage_c_NewShiur',               # enabled once a folder is open; opens a menu
    'recorded_lesson': '#ctl00_TopInternalPage_c_UploadShiurRecord', # "שיעור מוקלט" in that menu
    'edit_popup': '#CatPopupIframe',                                 # both forms open inside this frame
}
EDIT_FORM = {
    'title': '#ctl00_TopInternalPage_c_ShiurTitle',
    'recorded_at': '#ctl00_TopInternalPage_c_ShiurDate',            # value like 2026-12-22-06-38-49
    'page': '#ctl00_TopInternalPage_c_DafDD',                        # options: א, ב ... קעו (no quote marks)
    'tractate': '#ctl00_TopInternalPage_c_MasechetDD',
    'parsha': '#ctl00_TopInternalPage_c_ParashaDD',
    'book': '#ctl00_TopInternalPage_c_SeferDD',
    'save': '#ctl00_TopInternalPage_c_updateShiurButton',            # "שמירת הפרטים"
    'continue_upload': '#ctl00_TopInternalPage_StartUploadButton',   # "המשך להעלאת הקובץ" (upload form only)
    'cancel': '#ctl00_TopInternalPage_cancelButton',                 # "ביטול"
}
SFAT_EMET_BOOK = 'ספר שפת אמת'
UPLOAD_FRAME = {
    'frame': '#ctl00_TopInternalPage_c_ToraUploadIframe',           # inside the form's frame, from vault.kolhalashon.com
    'file_input': 'input[type="file"]',                              # hidden; files are set on it directly
    'continue': '#continue',                                         # "המשך": starts the upload
}
UPLOAD_PERCENT = re.compile(r'(\d{1,3})%\s*עלו')
UPLOAD_DONE = 'השיעור נקלט בהצלחה'
UPLOAD_TIMEOUT_SECONDS = 2 * 60 * 60   # 2 GB on a slow line
UPLOAD_STUCK_SECONDS = 20 * 60         # the percentage did not move for this long: stop waiting


# ── Getting to the right place ────────────────────────────────────────────────────────────────

def open_explorer(session):
    explorer = SETTINGS['kolhalashon']['explorer_url']
    page = browser.tab(session, SITE_PREFIX, explorer)
    if LOGIN_PAGE in page.evaluate('() => location.href'):
        log_in(page, explorer)
    rav = SETTINGS['kolhalashon']['rav_name']
    try:
        page.locator(EXPLORER['tree_folder']).filter(has_text=rav).first.wait_for(timeout=30000)
    except Exception as error:
        raise StepFailed(f'סייר התיקיות של קול הלשון לא נפתח (לא מופיע "{rav}").') from error
    return page


def log_in(page, explorer):
    """The site logged us out: log in with the user name and password that Chrome saved for it.

    Chrome fills them into the form by itself (password manager); a real click on the login button submits them.
    """
    page.locator(LOGIN['submit']).wait_for(timeout=30000)
    time.sleep(2)                        # give Chrome's password manager a moment to fill the form
    page.locator(LOGIN['user']).click()  # Chrome exposes autofilled values to the page only after an interaction
    remember = page.locator(LOGIN['remember_me'])
    if remember.count() and not remember.is_checked():
        remember.check()
    page.locator(LOGIN['submit']).click()
    if not browser.wait_for_url(page, explorer, seconds=30):
        raise StepFailed('ההתחברות לקול הלשון נכשלה. צריך לשמור ב-Chrome (בפרופיל ההפצה) את שם המשתמש והסיסמה של האתר.')


def open_folder(page, names):
    """Walk down a folder path. The first name is a top folder in the tree on the right (one click); every
    next name is looked for only among the sub-folders of the folder just opened (double click), because the
    same name can exist under several top folders (e.g. "דרשות" in Hebrew and in Yiddish)."""
    for depth, name in enumerate(names):
        exact = page.get_by_text(name, exact=True)
        target = page.locator(EXPLORER['tree_folder'] if depth == 0 else EXPLORER['folder_box']).filter(has=exact)
        deadline = time.monotonic() + 20
        while target.count() != 1:
            if time.monotonic() > deadline:
                where = 'בעץ התיקיות' if depth == 0 else f'בתוך "{names[depth - 1]}"'
                raise StepFailed(f'בקול הלשון לא נמצאה תיקייה אחת בשם "{name}" {where} ({" › ".join(names)}).')
            time.sleep(0.5)
        folder_id = re.search(r"'(\d+)'", target.get_attribute('onclick')).group(1)
        if depth == 0:
            target.click()
        else:
            target.dblclick()
        wait_for_open_folder(page, folder_id, name)
    wait_for_records(page)


def wait_for_open_folder(page, folder_id, name):
    """The toolbar's actions carry the id of the open folder: wait until they carry this one."""
    toolbar = page.locator(f'{EXPLORER["toolbar_action"]}[onclick*="\'{folder_id}\'"]')
    deadline = time.monotonic() + 20
    while not toolbar.count():
        if time.monotonic() > deadline:
            raise StepFailed(f'התיקייה "{name}" לא נפתחה בקול הלשון.')
        time.sleep(0.5)


def wait_for_records(page, seconds=20):
    """The folder's lessons arrive by a background request: wait until their number stops changing."""
    rows = page.locator(EXPLORER['record_row'])
    deadline, last, steady_since = time.monotonic() + seconds, -1, time.monotonic()
    while time.monotonic() < deadline:
        count = rows.count()
        if count != last:
            last, steady_since = count, time.monotonic()
        elif count and time.monotonic() - steady_since >= 2:
            return
        time.sleep(0.5)


# ── Finding the record ────────────────────────────────────────────────────────────────────────

def length_in_seconds(text):
    return [int(h or 0) * 3600 + int(m) * 60 + int(s)
            for h, m, s in re.findall(r'(?<!\d)(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?!\d)', text)]


def find_records(page, lesson):
    """The rows of the submission date (the site shows Hebrew dates) whose length matches the lesson."""
    # Not a plain "contains": "ב' טבת" is inside "יב' טבת".
    date = re.compile('(?<![\u05d0-\u05ea])' + re.escape(hebrew_date(lesson['day'])))
    rows = page.locator(EXPLORER['record_row']).filter(has_text=date)
    candidates = rows.all()
    seconds = lesson['media_info'].get('seconds')
    if seconds:
        candidates = [row for row in candidates
                      if any(abs(length - seconds) <= LENGTH_TOLERANCE_SECONDS for length in length_in_seconds(row.inner_text()))]
    return candidates


def same_recording(page, lesson, tolerance=3):
    """Before an upload: a row of this date with exactly our length (an earlier attempt that did go through), or ''.
    A lesson uploaded in the last minutes is still hidden, so this does not catch everything."""
    seconds = lesson['media_info'].get('seconds')
    for row in find_records(page, lesson) if seconds else []:
        if any(abs(length - seconds) <= tolerance for length in length_in_seconds(row.inner_text())):
            return ' '.join(row.inner_text().split())[:80]
    return ''


def record_id(row):
    return re.search(r"'(\d+)'", row.get_attribute('onclick')).group(1)


def choose(form, field, label, form_button):
    """Pick an option in one of the form's lists. Some lists reload the form when changed (ASP.NET postback):
    wait for it to come back and check that the choice held."""
    select = form.locator(EDIT_FORM[field])
    if select.evaluate('s => s.selectedOptions[0]?.text') == label:
        return
    reloads = 'doPostBack' in (select.get_attribute('onchange') or '')
    select.select_option(label=label)
    if reloads:
        time.sleep(3)
        form.locator(form_button).wait_for(timeout=30000)
    if form.locator(EDIT_FORM[field]).evaluate('s => s.selectedOptions[0]?.text') != label:
        raise StepFailed(f'בטופס של קול הלשון לא הצלחתי לבחור "{label}". לא נשמר כלום.')


def open_edit_form(page, row, shiur_id):
    """Select the row, then "עריכת קטגוריות" - only once the site has attached the button to this record."""
    button = page.locator(EXPLORER['edit_categories'])
    deadline = time.monotonic() + 20
    while shiur_id not in (button.get_attribute('onclick') or ''):
        if time.monotonic() > deadline:
            raise StepFailed(f'לא הצלחתי לבחור את רשומה {shiur_id} בקול הלשון.')
        row.click()
        time.sleep(1)
    button.click()


# ── edit ──────────────────────────────────────────────────────────────────────────────────────

def page_option(page_name):
    """'כ"ג' -> 'כג': the "דף" list has no quote marks."""
    return re.sub('["\'״׳]', '', page_name).strip()


def edit(context, page):
    lesson, values = context.lesson, naming.kolhalashon_values(context.lesson)
    open_folder(page, plan.kolhalashon_folder(lesson))
    rows = find_records(page, lesson)
    if not rows:
        if context.attempts <= 1:
            raise TryLater('הרשומה של היום עוד לא מופיעה בקול הלשון.',
                           SETTINGS['kolhalashon']['missing_record_retry_minutes'])
        raise StepFailed(f'גם בניסיון החוזר לא נמצאה בקול הלשון רשומה מ-{hebrew_date(lesson["day"])} באורך המתאים.')
    if len(rows) > 1:
        raise StepFailed(f'נמצאו {len(rows)} רשומות מתאימות בקול הלשון. לא שונה כלום. צריך לבחור ידנית.')
    row, shiur_id = rows[0], record_id(rows[0])
    row_text = ' '.join(row.inner_text().split())
    open_edit_form(page, row, shiur_id)
    form = page.frame_locator(f'{EXPLORER["edit_popup"]}[src*="ShiurID={shiur_id}"]')
    form.locator(EDIT_FORM['save']).wait_for(timeout=30000)

    recorded_at = form.locator(EDIT_FORM['recorded_at']).input_value()
    if not recorded_at.startswith(lesson['day']):
        raise StepFailed(f'בטופס העריכה של רשומה {shiur_id} מופיע תאריך הקלטה {recorded_at}, לא {lesson["day"]}. לא שונה כלום.')

    expected = []                        # what the row must show after saving
    # The order matters: some lists reload the form when chosen, which would wipe what was typed before.
    if lesson['kind'] == 'daf':
        choose(form, 'tractate', values['tractate'], EDIT_FORM['save'])
        if values.get('page'):
            choose(form, 'page', page_option(values['page']), EDIT_FORM['save'])
            expected.append(f'דף {page_option(values["page"])}')
    if lesson['kind'] == 'sfat' and values.get('parsha'):
        choose(form, 'parsha', values['parsha'], EDIT_FORM['save'])
    if values.get('title'):
        form.locator(EDIT_FORM['title']).fill(values['title'])
        expected.append(values['title'])

    if context.dry_run:
        form.locator(EDIT_FORM['cancel']).click()
        return f'בדיקה בלבד: נמצאה רשומה יחידה {shiur_id} ({row_text[:80]}), השדות מולאו, לא נשמר'
    form.locator(EDIT_FORM['save']).click()
    confirm_saved(page, shiur_id, expected)
    return f'רשומה {shiur_id} עודכנה · ' + ', '.join(f'{k}: {v}' for k, v in values.items() if v) + f' · {link(shiur_id)}'


def confirm_saved(page, shiur_id, expected):
    """After saving, the record's row in the explorer must show the new values."""
    row = page.locator(f'tr[onclick^="ActivateShiurOptions(\'{shiur_id}\'"]')
    # Whole words: "דף כ" is also the beginning of "דף כג".
    values = [re.compile(re.escape(value) + '(?![\u05d0-\u05ea])') for value in expected]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        time.sleep(4)               # also lets the click reach the site, if the row held these values before
        try:
            text = row.first.inner_text(timeout=2000)
            if all(value.search(text) for value in values):
                return
        except Exception:
            pass
    raise StepUncertain(f'לחצתי "שמירת הפרטים" ברשומה {shiur_id}, אבל השורה לא מציגה את הערכים החדשים. צריך לבדוק בקול הלשון.')


# ── upload ────────────────────────────────────────────────────────────────────────────────────

def upload(context, page):
    lesson = context.lesson
    path = context.file(context.params['file'])
    if path.stat().st_size > SETTINGS['kolhalashon']['upload_limit_bytes']:
        raise StepFailed('הקובץ גדול מהמגבלה של קול הלשון.')
    folder = plan.kolhalashon_folder(lesson)
    if not folder:
        raise StepFailed('לא נקבעה ב-settings.toml תיקייה בקול הלשון לשיעור מהסוג הזה. צריך להעלות ידנית וללחוץ "בוצע ידנית".')
    if not lesson['parsha']:
        raise StepFailed('אין פרשת שבוע לתאריך הזה (חג?). צריך להעלות ולסווג ידנית.')
    open_folder(page, folder)
    if existing := same_recording(page, lesson):
        raise StepFailed(f'בתיקייה בקול הלשון כבר יש שיעור מהיום באותו אורך בדיוק ({existing}). לא הועלה עותק נוסף. '
                         'אם זה השיעור הזה, יש ללחוץ "בוצע ידנית".')
    page.locator(EXPLORER['new_lesson']).hover()
    page.locator(EXPLORER['recorded_lesson']).click()
    form = page.frame_locator(f'{EXPLORER["edit_popup"]}[src*="MainFolderID="]')
    form.locator(EDIT_FORM['continue_upload']).wait_for(timeout=30000)
    # The order matters: choosing a book reloads the form, which would wipe what was typed before.
    if lesson['kind'] == 'sfat':
        choose(form, 'book', SFAT_EMET_BOOK, EDIT_FORM['continue_upload'])
    choose(form, 'parsha', lesson['parsha'], EDIT_FORM['continue_upload'])
    title = naming.kolhalashon_values(lesson)['title']      # Sfat Emet: only the year of the passage
    if title:
        form.locator(EDIT_FORM['title']).fill(title)
    if context.dry_run:
        form.locator(EDIT_FORM['cancel']).click()
        return f'בדיקה בלבד: טופס ההעלאה ב-{" › ".join(folder)} מולא, לא נשלח'

    form.locator(EDIT_FORM['continue_upload']).click()
    vault = form.frame_locator(UPLOAD_FRAME['frame'])
    choose_file(vault, path)
    vault.locator(UPLOAD_FRAME['continue']).click()
    context.report(0, 'מעלה לקול הלשון')
    wait_for_upload(context, page)
    return f'הועלה לקול הלשון ל-{" › ".join(folder)} · "{title or lesson["title"]}" · {path.stat().st_size / 1e6:.0f} מ״ב'


def choose_file(vault, path):
    """Give the file to the upload frame, and make sure it took it: only then its "המשך" button appears.

    The frame listens to its file field only once it has finished loading. On 24.12.2026 it loaded slowly, the file
    was set too early, the frame ignored it and the button stayed hidden."""
    chooser = vault.locator(UPLOAD_FRAME['file_input'])
    for attempt in range(6):
        vault.locator('body').evaluate("""() => new Promise(ready => document.readyState === 'complete' ? ready()
            : addEventListener('load', () => setTimeout(ready, 300)))""", timeout=60000)
        if attempt == 0:
            chooser.set_input_files(str(path))
        else:                            # the same file again is no change for the browser: only tell the frame again
            chooser.dispatch_event('change')
        try:
            vault.locator(UPLOAD_FRAME['continue']).wait_for(state='visible', timeout=5000)
            return
        except Exception:
            pass                         # still hidden: the frame did not notice the file
    raise StepFailed('חלון ההעלאה של קול הלשון לא קיבל את הקובץ. לא הועלה כלום, ואפשר ללחוץ "לנסות שוב".')


def wait_for_upload(context, page):
    """Follow the upload frame's percentage until the form says the lesson was received."""
    popup = page.frame_locator(EXPLORER['edit_popup'])
    vault = popup.frame_locator(UPLOAD_FRAME['frame'])
    deadline, last_percent, moved = time.monotonic() + UPLOAD_TIMEOUT_SECONDS, None, time.monotonic()
    while time.monotonic() < deadline:
        if page.is_closed():
            raise StepUncertain('הלשונית של קול הלשון נסגרה באמצע ההעלאה. צריך לבדוק באתר אם השיעור נקלט.')
        if time.monotonic() - moved > UPLOAD_STUCK_SECONDS:
            break
        try:
            if UPLOAD_DONE in popup.locator('body').inner_text(timeout=5000):
                return
        except Exception:
            pass                         # the form is being replaced right now
        try:
            found = UPLOAD_PERCENT.search(vault.locator('body').inner_text(timeout=5000))
            if found and found.group(1) != last_percent:
                last_percent, moved = found.group(1), time.monotonic()
                context.report(int(last_percent), 'מעלה לקול הלשון')
        except Exception:
            pass                         # the upload frame closes when the upload ends
        time.sleep(3)
    raise StepUncertain('ההעלאה לקול הלשון לא אושרה בזמן. צריך לבדוק באתר אם השיעור נקלט.')


def run(context):
    with browser.session() as session:
        page = open_explorer(session)
        context.report(None, 'עובד בקול הלשון')
        if context.params['mode'] == 'edit':
            return edit(context, page)
        return upload(context, page)
