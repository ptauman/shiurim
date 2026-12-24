"""The result email: one plain line for every place. Runs last, after success or failure alike.

compose() writes it for both ways of sending; run() sends through the Gmail API."""

import base64
import re
from datetime import date, datetime
from email.message import EmailMessage

from app.connections import google
from app.lessons import plan
from app.settings import SETTINGS

MARKS = {'done': '✔', 'failed': '✘', 'uncertain': '?', 'skipped': '↷', 'pending': '–', 'waiting': '…'}     # what failed is seen at a glance
LINK = re.compile(r'https?://\S+')
SIZE = re.compile(r'[\d,.]+ מ״ב')
WHATSAPP = re.compile(r'whatsapp_([a-z]+)_(audio|video)')
GROUPS = {'main': 'קבוצה ראשית', 'daf': 'קבוצת דף היומי', 'sfat': 'קבוצת שפת אמת'}
FILES = {'audio': 'שמע', 'video': 'וידאו'}
PLACES = {'convert': 'הכנת הקבצים', 'youtube': 'יוטיוב', 'drive_lesson': 'דרייב: השיעור', 'drive_archive': 'דרייב: קובץ המקור',
          'kolhalashon': 'קול הלשון', 'kolhalashon_link': 'קול הלשון: קישור לשיעור'}
NOT_DONE = {'failed': 'נכשל', 'uncertain': 'לא ברור אם בוצע, צריך לבדוק', 'skipped': 'לא נשלח, לפי הבחירה'}
BY_HAND = 'סומן ידנית כבוצע'         # how actions.mark_done() begins the receipt


def place(step):
    if found := WHATSAPP.fullmatch(step['key']):
        return f'וואטסאפ: {FILES[found[2]]} {GROUPS[found[1]]}'
    return PLACES.get(step['key'], step['label'])


def beginning(step):
    name = place(step)
    return f'{MARKS.get(step["state"], "•")} {name}' + (' - ' if ':' in name else ': ')


def clock(at, day):
    """19:05, and the date too when it is not the day of the lesson."""
    at = datetime.fromtimestamp(at)
    return f'{at:%H:%M}' if f'{at:%Y-%m-%d}' == day else f'{at:%H:%M} ({at:%d.%m.%Y})'


def what_was_done(lesson, step):
    """(what was done, how its hour is called)"""
    receipt = step['receipt'] or ''
    if receipt.startswith(BY_HAND):
        return LINK.sub('', receipt).strip(' ·'), 'שעה'
    if 'לא הועלה שוב' in receipt:
        return 'כבר היה שם, לא הועלה שוב', 'שעה'
    if step['key'].startswith('whatsapp_'):
        return 'נשלח לקבוצת ' + step['label'].split('לקבוצת ', 1)[-1], 'שעת העלאה'
    if step['key'] == 'kolhalashon' and plan.kolhalashon_mode(lesson) == 'edit':
        return 'השם והקטגוריות עודכנו', 'שעת עדכון'
    return 'הועלה', 'שעת העלאה'


def line(lesson, step, link=''):
    if step['state'] != 'done':
        text = NOT_DONE.get(step['state'], 'לא בוצע')
        return beginning(step) + text + (f'. {step["detail"]}' if step['detail'] and step['state'] != 'skipped' else '')
    receipt = step['receipt'] or ''
    done, hour = what_was_done(lesson, step)
    size = SIZE.search(receipt)
    found = LINK.search(receipt)
    link = link or (found.group() if found else '')
    at = step['updated_at']
    published = lesson['media_info'].get('youtube') if step['key'] == 'youtube' else None
    if published and published['id'] in link:           # it was public only later, after YouTube had processed it
        at = published['published_at']
    return (beginning(step) + done + (f', {size.group()}' if size else '') + '.' + (f' קישור: {link}' if link else '')
            + (f' {hour}: {clock(at, lesson["day"])}' if at else ''))


def compose(lesson, steps):
    others = [step for step in steps if step['key'] != 'email']
    problems = [step for step in others if step['state'] not in ('done', 'skipped')]
    outcome = 'הצלחה' if not problems else 'דרוש טיפול'
    by_key = {step['key']: step for step in others}
    # Kol HaLashon and its link are two steps, and one line here.
    khl_link = by_key.get('kolhalashon_link', {})
    link = LINK.search(khl_link.get('receipt') or '') if khl_link.get('state') == 'done' else None
    lines = [f'שיעור: {lesson["title"]}', f'תאריך: {date.fromisoformat(lesson["day"]):%d.%m.%Y}', f'תוצאה: {outcome}', '']
    for step in others:
        if step['state'] in ('done', 'skipped') and step['key'] in ('convert', 'kolhalashon_link'):
            continue
        lines.append(line(lesson, step, link.group() if link and step['key'] == 'kolhalashon' else ''))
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
