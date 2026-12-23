"""WhatsApp step with a fixed browser script (Playwright), in the publishing Chrome.

One step sends one file to one group:
  audio    -> attached through "Audio", no caption
  whatsapp -> attached through "Document", file name and caption = the lesson title

Every selector is in SELECTORS / MENU_ITEMS below. When WhatsApp changes its page, this is the only
place to fix. Check without sending:  python -m app try-step <lesson id> <step key>
"""

import re
import time

from app.connections import browser
from app.steps.common import StepFailed, StepUncertain, log_error

URL = 'https://web.whatsapp.com/'
SEND_TIMEOUT_SECONDS = 20 * 60            # a 150 MB video can take a while to upload
CLICK_TIMEOUT_MS = 120_000                # after the click WhatsApp prepares the file, and the page does not answer
UNTOUCHED_SECONDS = 180                   # the message still did not appear in the chat: the click was not taken

SELECTORS = {
    'chat_list': '#pane-side',
    'qr_code': 'canvas[aria-label*="QR" i], [data-ref] canvas',
    'search_box': '#side input[role="textbox"], #side [contenteditable="true"][role="textbox"]',
    'chat_header': '#main header',
    'attach_button': ('#main footer button[aria-label="צירוף"], #main footer button[aria-label="Attach"], '
                      '#main footer [data-icon="plus-rounded"], #main footer [data-icon="plus"], '
                      '#main footer [data-icon="attach-menu-plus"]'),
    'caption_box': ('[contenteditable="true"][aria-label*="כיתוב"], [contenteditable="true"][aria-label*="caption" i], '
                    '[contenteditable="true"][aria-placeholder*="כיתוב"], [contenteditable="true"][aria-placeholder*="caption" i]'),
    'preview_close': '[role="button"][aria-label="סגירה"], [role="button"][aria-label="Close"]',
    'send_button': ('[role="button"][aria-label="שליחת הפריט שנבחר"], [role="button"][aria-label^="Send selected" i], '
                    '[role="button"][aria-label="שליחה"], [role="button"][aria-label="Send"], '
                    'button[aria-label="שליחה"], button[aria-label="Send"], [data-icon="send"], '
                    '[data-icon="wds-ic-send-filled"]'),
}
MENU_ITEMS = {
    'audio': re.compile(r'^\s*(שמע|Audio)\s*$', re.I),
    'document': re.compile(r'^\s*(מסמך|Document)\s*$', re.I),
}

# Runs in the page: our new message, as {id, sent}, or null when it is not in the chat yet.
# sent = WhatsApp marks it with one or two ticks. Until then it is still uploading.
# A message of ours carries the sender label "את/ה:" ("You:"), and once WhatsApp's server accepted it,
# a status label: sent / delivered / read (one tick, two ticks, blue ticks).
NEW_MESSAGE = """({previous, filename, audio}) => {
  const rows = [...document.querySelectorAll('#main [data-id]')];
  // Only what comes after the last message that was there before (older ones may still load above it).
  const lastKnown = rows.reduce((last, row, i) => previous.includes(row.getAttribute('data-id')) ? i : last, -1);
  if (previous.length && lastKnown < 0) return null;
  let waiting = null;
  for (const row of rows.slice(lastKnown + 1)) {
    const id = row.getAttribute('data-id');
    const ours = row.querySelector('[aria-label="את/ה:"], [aria-label="You:"]') || row.querySelector('.message-out');
    const sent = [...row.querySelectorAll('[aria-label]')].some(e =>
      /^\\s*(נשלחה|נמסרה|נקראה|sent|delivered|read)\\s*$/i.test(e.getAttribute('aria-label')))
      || row.querySelector('[data-icon="msg-check"], [data-icon="msg-dblcheck"], [data-icon="msg-dblcheck-ack"]');
    const matches = audio
      ? row.querySelector('[data-testid*="audio"], audio, [aria-label*="השמעת"], [aria-label*="Play" i]')
      : row.innerText.includes(filename);
    if (ours && matches && sent) return {id, sent: true};
    if (ours && matches) waiting = {id, sent: false};
  }
  return waiting;
}"""


def wait_until_ready(page):
    page.locator(f'{SELECTORS["chat_list"]}, {SELECTORS["qr_code"]}').first.wait_for(timeout=90000)
    if page.locator(SELECTORS['qr_code']).first.is_visible():
        raise StepFailed('וואטסאפ בדפדפן ההפצה לא מחובר: צריך לסרוק קוד QR (python -m app open-browser).')


def exactly(name):
    """Matches the name exactly, ignoring the direction marks WhatsApp wraps around names and numbers."""
    marks = '[\u200e\u200f\u202a-\u202e\u2066-\u2069]*'
    return re.compile(f'^{marks}{re.escape(name)}{marks}$')


def open_chat(page, group):
    search = page.locator(SELECTORS['search_box']).first
    search.click()
    search.fill(group)
    result = page.locator(SELECTORS['chat_list']).get_by_title(exactly(group))
    try:
        result.first.wait_for(timeout=15000)
    except Exception as error:
        raise StepFailed(f'הקבוצה "{group}" לא נמצאה בוואטסאפ.') from error
    if result.count() != 1:
        raise StepFailed(f'נמצאו {result.count()} צ׳אטים בשם "{group}". לא נשלח כלום.')
    result.click()
    header = page.locator(SELECTORS['chat_header']).get_by_text(exactly(group))
    try:
        header.first.wait_for(timeout=15000)
    except Exception as error:
        raise StepFailed(f'הצ׳אט שנפתח אינו "{group}". לא נשלח כלום.') from error


def message_ids(page):
    """Ids of every message already in the chat, so a new one can be told apart.

    The messages arrive a moment after the chat opens: wait until they stop changing. An old message that
    arrived later would look like the one we are about to send."""
    deadline, last, steady_since = time.monotonic() + 30, None, time.monotonic()
    while time.monotonic() < deadline:
        ids = page.locator('#main [data-id]').evaluate_all("rows => rows.map(r => r.getAttribute('data-id'))")
        if ids != last:
            last, steady_since = ids, time.monotonic()
        elif time.monotonic() - steady_since >= (2.5 if ids else 10):
            break
        time.sleep(0.4)
    return last or []


def attach(page, path, menu):
    page.locator(SELECTORS['attach_button']).first.click()
    item = page.get_by_role('menuitem', name=MENU_ITEMS[menu]).or_(
        page.get_by_role('button', name=MENU_ITEMS[menu])).or_(page.get_by_text(MENU_ITEMS[menu]))
    with page.expect_file_chooser(timeout=15000) as chooser:
        item.first.click()
    chooser.value.set_files(str(path))
    page.locator(SELECTORS['send_button']).first.wait_for(timeout=60000)


def wait_until_sent(context, page, before, name, is_audio):
    """Stay in the chat until WhatsApp marks the message as sent. Leaving earlier closes the tab and cuts the upload."""
    started, uploading, problem = time.monotonic(), False, None
    while time.monotonic() - started < SEND_TIMEOUT_SECONDS:
        try:
            message = page.evaluate(NEW_MESSAGE, dict(previous=before, filename=name, audio=is_audio))
        except Exception as error:
            problem = error
            if page.is_closed():
                break
            message = None
        if message and message['sent']:
            return message['id']
        if message and not uploading:
            uploading = True
            context.report(None, 'וואטסאפ מעלה את הקובץ')
        if not uploading and time.monotonic() - started > UNTOUCHED_SECONDS:
            break
        time.sleep(1)
    raise StepUncertain('לא התקבל אישור שההודעה נשלחה. צריך לבדוק בקבוצה לפני ניסיון נוסף.') from problem


def run(context):
    params = context.params
    group, is_audio = params['group'], params['file'] == 'audio'
    name = context.lesson['title'] + ('.mp3' if is_audio else '.mp4')
    with context.file_named(params['file'], name) as path, browser.session() as session:
        page = browser.tab(session, URL, URL)
        context.report(None, 'פותח את וואטסאפ')
        wait_until_ready(page)
        open_chat(page, group)
        size_mb = path.stat().st_size / 1e6
        before = message_ids(page)
        context.report(None, 'מצרף את הקובץ')
        attach(page, path, 'audio' if is_audio else 'document')
        if params['caption']:
            page.locator(SELECTORS['caption_box']).last.fill(params['caption'])
        if context.dry_run:
            close = page.locator(SELECTORS['preview_close']).first
            close.click() if close.is_visible() else page.keyboard.press('Escape')
            return f'בדיקה בלבד: הקבוצה נמצאה והקובץ צורף, לא נשלח · {group}'
        send = page.locator(SELECTORS['send_button']).last
        send.wait_for(timeout=15000)
        context.report(None, 'שולח וממתין לאישור של וואטסאפ')
        try:            # from the click on, any problem means "maybe sent": a person looks before another attempt
            send.click(timeout=CLICK_TIMEOUT_MS)
        except Exception as error:
            log_error(f'click on send: {error}')        # it may have gone through: the chat will tell
        message_id = wait_until_sent(context, page, before, name, is_audio)
    return f'נשלח לקבוצה {group} · "{name}" · {size_mb:.0f} מ״ב · הודעה {message_id[-12:]}'
