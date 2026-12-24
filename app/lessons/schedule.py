"""The kind of lesson that the form opens on, by day and hour. Only a starting point: a person can choose another.

The hours are in settings.private.toml ([opening] hours), and are never written in the code or in the notes.
"""

import sys
from datetime import datetime

from app.lessons.naming import KINDS, LANGUAGES
from app.settings import SETTINGS

DAYS = ('שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת', 'ראשון')       # as datetime.weekday() counts
OTHERWISE = dict(kind='other', language='he')


def minutes(text):
    hour, minute = text.split(':')
    return int(hour) * 60 + int(minute)


def includes(row, now):
    start, end, minute, day = minutes(row['from']), minutes(row['to']), now.hour * 60 + now.minute, now.weekday()
    if start < end:
        fits = start <= minute < end
    else:                               # over midnight: the hours after it belong to the day before
        fits = minute >= start or minute < end
        day = (day - 1) % 7 if minute < end else day
    return fits and DAYS[day] in row.get('days', DAYS)


def opening(now=None):
    now = now or datetime.now()
    for row in SETTINGS.get('opening', {}).get('hours', []):
        try:
            if includes(row, now) and row['kind'] in KINDS and row['language'] in LANGUAGES:
                return dict(kind=row['kind'], language=row['language'])
        except (KeyError, ValueError, AttributeError) as error:         # a typing mistake must not close the form
            print(f'settings.private.toml, [opening]: {type(error).__name__}: {error}', file=sys.stderr)
    return OTHERWISE
