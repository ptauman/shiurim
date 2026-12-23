"""Today's date, the weekly parsha and the Daf Yomi tractate, by Jerusalem time."""

import datetime as dt
from zoneinfo import ZoneInfo

from pyluach import dates, parshios

# Tractates of the Daf Yomi cycle with their number of pages (the cycle starts at page 2).
TRACTATES = [
    ('ברכות', 64), ('שבת', 157), ('עירובין', 105), ('פסחים', 121), ('שקלים', 22), ('יומא', 88),
    ('סוכה', 56), ('ביצה', 40), ('ראש השנה', 35), ('תענית', 31), ('מגילה', 32), ('מועד קטן', 29),
    ('חגיגה', 27), ('יבמות', 122), ('כתובות', 112), ('נדרים', 91), ('נזיר', 66), ('סוטה', 49),
    ('גיטין', 90), ('קידושין', 82), ('בבא קמא', 119), ('בבא מציעא', 119), ('בבא בתרא', 176),
    ('סנהדרין', 113), ('מכות', 24), ('שבועות', 49), ('עבודה זרה', 76), ('הוריות', 14),
    ('זבחים', 120), ('מנחות', 110), ('חולין', 142), ('בכורות', 61), ('ערכין', 34), ('תמורה', 34),
    ('כריתות', 28), ('מעילה', 22), ('קינים', 4), ('תמיד', 10), ('מידות', 4), ('נדה', 73),
]
CYCLE_START = dt.date(2020, 1, 5)
CYCLE_DAYS = 2711


def today():
    return dt.datetime.now(ZoneInfo('Asia/Jerusalem')).date()


def parsha_of_week(day):
    """The parsha read on the coming Shabbat in Israel. Empty on a festival with no parsha."""
    saturday = day + dt.timedelta(days=(5 - day.weekday()) % 7)
    name = parshios.getparsha_string(dates.GregorianDate.from_pydate(saturday), israel=True, hebrew=True)
    return name or ''


def daf_yomi_tractate(day):
    remaining = (day - CYCLE_START).days % CYCLE_DAYS
    for name, pages in TRACTATES:
        if remaining < pages - 1:
            return name
        remaining -= pages - 1
    return TRACTATES[-1][0]


def hebrew_date(day):
    """'2026-12-22' -> "יב' טבת, תשפ'ז": the way Kol HaLashon writes a date in its lists."""
    parts = dates.GregorianDate(*map(int, day.split('-'))).to_heb().hebrew_date_string().split(' ')
    day_letters, month, year = parts[0], ' '.join(parts[1:-1]), parts[-1]
    day_letters = day_letters.replace('׳', '').replace('״', '') + "'"
    return f"{day_letters} {month.replace(chr(0x5f3), chr(39))}, {year.replace(chr(0x5f4), chr(39))}"


def describe_today():
    day = today()
    return dict(day=str(day), parsha=parsha_of_week(day), tractate=daf_yomi_tractate(day))
