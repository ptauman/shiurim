"""The result email, through the Gmail API. Runs last, after success or failure alike."""

import base64
import re
from email.message import EmailMessage

from app.connections import google
from app.lessons.naming import KINDS
from app.settings import SETTINGS

MARKS = {'done': '✔', 'failed': '✘', 'uncertain': '?', 'skipped': '↷', 'pending': '–', 'waiting': '…'}
LINK = re.compile(r'https?://\S+')
SITES = [('youtube', 'YouTube'), ('kolhalashon', 'קול הלשון'), ('kolhalashon_link', 'קול הלשון'),
         ('drive_lesson', 'Google Drive'), ('drive_archive', 'Google Drive · קובץ המקור')]


def links(steps):
    """[(site, link)] for every site this lesson is on. WhatsApp has no links."""
    receipts = {step['key']: step['receipt'] or '' for step in steps if step['state'] == 'done'}
    return [(site, found.group()) for key, site in SITES if (found := LINK.search(receipts.get(key, '')))]


def compose(lesson, steps):
    others = [step for step in steps if step['key'] != 'email']
    problems = [step for step in others if step['state'] != 'done' and step['state'] != 'skipped']
    outcome = 'הצלחה' if not problems else 'דרוש טיפול'
    lines = [
        f'שיעור: {lesson["title"]}',
        f'סוג: {KINDS[lesson["kind"]]} · תאריך הגשה: {lesson["day"]}',
        f'קובץ מקור: {lesson["original_name"]}',
        f'מספר שיעור במערכת: {lesson["id"]}',
        f'תוצאה: {outcome}',
        '',
    ]
    found = links(steps)
    if found:
        lines += ['קישורים:', *[f'{site}: {address}' for site, address in found], '']
    for step in others:
        if step['key'] == 'kolhalashon_link' and LINK.search(step['receipt'] or ''):
            continue                    # only the link, and it is above
        text = re.sub(r'(\s*·)?\s*https?://\S+', '', step['receipt']) if step['state'] == 'done' else (step['detail'] or 'לא בוצע')
        lines.append(f'{MARKS.get(step["state"], "•")} {step["label"]} — {text}')
    return f'הפצת שיעורים · {outcome} · {lesson["title"]}', '\n'.join(lines)


def run(context):
    subject, body = compose(context.lesson, context.steps)
    message = EmailMessage()
    message['From'] = SETTINGS['accounts']['sender']
    message['To'] = SETTINGS['accounts']['owner']
    message['Subject'] = subject
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode('ascii')
    sent = google.service('gmail', 'v1').users().messages().send(userId='me', body=dict(raw=raw)).execute()
    return f'נשלח אל {message["To"]} · מזהה הודעה {sent["id"]}'
