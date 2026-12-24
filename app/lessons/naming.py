"""Lesson titles: cleaning, validation and derived names (archive, YouTube, Kol HaLashon values)."""

import re

from app.settings import SETTINGS

KINDS = {'daf': 'דף היומי', 'chumash': 'חומש רש״י', 'sfat': 'שפת אמת', 'other': 'אחר'}
LANGUAGES = {'he': 'עברית', 'yi': 'יידיש'}
DAILY_KINDS = ('daf', 'chumash')
RANGE_SEPARATORS = r'\s*[-–—־,]\s*'


def clean_title(title):
    # Windows file names cannot hold a double quote, so gershayim become two single quotes.
    # One space between words: web pages show only one, and the steps look for the title there.
    return ' '.join(title.split()).replace('"', "''").replace('״', "''")


def title_problem(title):
    """A Hebrew explanation of what is wrong with the title, or None."""
    if not title:
        return 'יש להזין שם לשיעור.'
    if title.endswith('.') or title.startswith('.'):
        return 'השם לא יכול להתחיל או להסתיים בנקודה.'
    forbidden = sorted(set(re.findall(r'[<>:"/\\|?*]', title)))
    if forbidden:
        return 'השם מכיל תווים שאסורים בשם קובץ: ' + ' '.join(forbidden)
    if re.search(r'[\x00-\x1f]', title):
        return 'השם מכיל מעבר שורה או תו בקרה.'
    if re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(?:\..*)?', title, re.I):
        return 'זה שם שמור של Windows. יש לבחור שם אחר.'
    if len(title.encode('utf-8')) > 200:
        return 'השם ארוך מדי.'
    return None


def archive_name(title, extension):
    return f'{title} קובץ מקור{extension}'


def title_with_language(lesson):
    """The name in Drive and on YouTube. Sfat Emet is taught in both languages, and there both go to the same place,
    so the language is added. WhatsApp and Kol HaLashon keep the plain title: there each language has its own place."""
    title = lesson['title']
    written = {'he': ('עברית',), 'yi': ('יידיש', 'אידיש')}[lesson['language']]
    if lesson['kind'] != 'sfat' or any(word in title.split() for word in written):
        return title
    return f'{title} {LANGUAGES[lesson["language"]]}'


def youtube_title(lesson):
    return SETTINGS['youtube']['title_template'].format(title=title_with_language(lesson))


def daf_pages(detail):
    """'כ"ג-כ"ה' -> ['כ"ג', 'כ"ה']"""
    return [page for page in re.split(RANGE_SEPARATORS, detail.strip()) if page]


def kolhalashon_values(lesson):
    """What to write in Kol HaLashon for this lesson."""
    kind, detail = lesson['kind'], lesson['detail'].strip()
    if kind == 'daf':
        pages = daf_pages(detail)
        # One page: the page goes in the category and the title is left alone.
        # A range: the first page goes in the category and the whole range in the title.
        return dict(page=pages[0] if pages else '', title=detail if len(pages) > 1 else '',
                    tractate=lesson['tractate'])
    if kind == 'chumash':
        return dict(title=detail, parsha=lesson['parsha'])
    if kind == 'sfat':
        # Only the year of the passage (e.g. תרנ"ח): the parsha is already in the categories.
        return dict(title=detail, parsha=lesson['parsha'])
    return dict(title=lesson['title'], parsha=lesson['parsha'])
