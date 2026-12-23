"""The result email with a fixed browser script (Playwright), in Gmail, in the publishing Chrome.

The text of the email comes from app/steps/email.py. Runs last, after success or failure alike.
When Gmail changes, SELECTORS is the place to fix.
Check without sending:  python -m app try-step <lesson id> email
"""

import time

from app.connections import browser
from app.settings import SETTINGS
from app.steps.common import StepFailed, StepUncertain, log_error
from app.steps.email import compose

GMAIL = 'https://mail.google.com/'
COMPOSE = f'{GMAIL}mail/u/0/?view=cm&fs=1'        # only the compose window
SENT_LIST = f'{GMAIL}mail/u/0/#sent'
CONFIRM_SECONDS = 120

SELECTORS = {
    'to': 'input[role="combobox"]:visible',
    'subject': 'input[name="subjectbox"]',
    'body': 'div[role="textbox"][contenteditable="true"]:visible',
    'send': '[role="button"][data-tooltip^="שליחה"], [role="button"][data-tooltip^="Send"]',
    'discard': '[role="button"][data-tooltip^="מחיקת טיוטה"], [role="button"][data-tooltip^="Discard draft"]',
}
# Runs in the page of the "sent" list: the ids of the emails with this subject, or null while the list is loading.
SENT_IDS = """subject => {
  const clean = text => text.replace(/\\s+/g, ' ').trim();
  const all = [...document.querySelectorAll('[data-legacy-last-message-id]')];
  if (!all.length) return null;
  return [...new Set(all.filter(e => clean(e.textContent) === clean(subject))
    .map(e => e.getAttribute('data-legacy-last-message-id')))];
}"""


def open_compose(session):
    """An empty compose window, of the publishing account and no other."""
    sender = SETTINGS['accounts']['sender']
    page = browser.tab(session, GMAIL, COMPOSE)
    try:
        page.locator(SELECTORS['subject']).first.wait_for(timeout=45000)
    except Exception as error:
        raise StepFailed('חלון כתיבת ההודעה של Gmail לא נפתח. צריך לוודא שפרופיל ההפצה מחובר ל-Gmail.') from error
    if sender.lower() not in page.title().lower():
        raise StepFailed(f'Gmail פתוח בחשבון אחר ולא ב-{sender}. המייל לא נשלח.')
    return page


def fill(page, recipient, subject, body):
    to = page.locator(SELECTORS['to']).first
    to.fill(recipient)
    to.press('Enter')
    try:
        page.locator(f'[data-hovercard-id="{recipient}"], [email="{recipient}"]').first.wait_for(timeout=10000)
    except Exception as error:
        raise StepFailed(f'Gmail לא קיבל את הנמען {recipient}. המייל לא נשלח.') from error
    page.locator(SELECTORS['subject']).first.fill(subject)
    page.locator(SELECTORS['body']).first.fill(body)


def open_sent_list(session, subject):
    """The "sent" list in a tab of its own, and the ids of the emails with this subject that are already there."""
    page = session.new_page()
    browser.navigate(page, SENT_LIST, GMAIL)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        ids = page.evaluate(SENT_IDS, subject)
        if ids is not None:
            return page, set(ids)
        time.sleep(1)
    raise StepFailed('רשימת "נשלח" של Gmail לא נטענה. המייל לא נשלח.')


def wait_until_sent(page, subject, before):
    """A new email with this subject in the "sent" list. The compose window closes itself after sending, sometimes
    before it says that the email was sent, so only the list is asked."""
    page.bring_to_front()
    started, reloaded = time.monotonic(), time.monotonic()
    while time.monotonic() - started < CONFIRM_SECONDS:
        try:
            if set(page.evaluate(SENT_IDS, subject) or ()) - before:
                return
            if time.monotonic() - reloaded > 20:
                reloaded = time.monotonic()
                page.evaluate('() => location.reload()')
        except Exception as error:
            log_error(f'sent list: {error}')            # reloading right now
        time.sleep(1.5)
    raise StepUncertain('Gmail לא אישר שהמייל נשלח. אפשר לבדוק בתיקיית "נשלח".')


def run(context):
    recipient = SETTINGS['accounts']['owner']
    subject, body = compose(context.lesson, context.steps)
    with browser.session() as session:
        context.report(None, 'כותב את מייל התוצאה')
        page = open_compose(session)
        fill(page, recipient, subject, body)
        if context.dry_run:
            page.locator(SELECTORS['discard']).first.click()
            return f'בדיקה בלבד: המייל אל {recipient} נכתב ונמחק, לא נשלח · "{subject}"'
        send = page.locator(SELECTORS['send']).first
        send.wait_for(timeout=15000)
        sent_list, before = open_sent_list(session, subject)
        page.bring_to_front()
        try:            # from the click on, any problem means "maybe sent"
            send.click()
        except Exception as error:
            log_error(f'click on send: {error}')        # the window may have closed because the email was sent
        wait_until_sent(sent_list, subject, before)
    return f'נשלח אל {recipient}'


def describe():
    """For "check"."""
    with browser.session() as session:
        open_compose(session)
    return [f'Gmail מחובר כ-{SETTINGS["accounts"]["sender"]}']
