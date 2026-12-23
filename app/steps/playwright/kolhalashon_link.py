"""The public link of a lesson that we uploaded to Kol HaLashon, for the result email.

After an upload the site processes the lesson, for minutes or (busy hours, heavy files) for hours. Until then it is
nowhere on the site and has no number. So this step looks at the rabbi's public page, and while the lesson is not there
it asks to be tried again later. The email waits for it. A lesson whose existing record is edited does not need this:
the record's number is known, and it is also the number in the public link (checked on 23.12.2026).

The page is read in the publishing Chrome: the site refuses programs that are not a browser.
"""

import re
import time

from app.connections import browser
from app.lessons import naming
from app.settings import SETTINGS
from app.steps.common import StepFailed, TryLater, log_error

SITE = 'https://www.kolhalashon.com/he/regularSite/'
NEWEST_FIRST = 7
SAME_LENGTH_SECONDS = 3

# Runs in the rabbi's page: the same request the page itself makes for its list, newest lessons first.
READ_LESSONS = """async ({rav, order}) => {
  const answer = await fetch('/api/Search/WebSite_GetRavShiurim/', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({PrefferedLanguage: 1, SearchOrder: order, FiltersArray: [], GeneralID: rav, CustomBool: false,
                          activefilterType: 'all', FromRow: 0, NumOfRows: 40})});
  if (!answer.ok) throw new Error('status ' + answer.status);
  return (await answer.json()).map(item => ({id: item.FileId, title: item.TitleHebrew || '', recorded: item.RecordDate || '',
                                             length: item.ShiurDuration || ''}));
}"""


def link(shiur_id):
    return f'{SITE}playShiur/{shiur_id}'


def plain(text):
    """Only letters and digits, one space between words: the site and the form write quote marks differently."""
    return ' '.join(re.sub(r'[^\w\s]', '', text.replace('_', ' ')).split())


def seconds(length):
    parts = re.fullmatch(r'(\d+):(\d{2}):(\d{2})', length)
    return int(parts[1]) * 3600 + int(parts[2]) * 60 + int(parts[3]) if parts else None


def own_title(title):
    """Without the ", פרשת ויחי, ספר בראשית" that the site adds."""
    return plain(re.sub(r'(,\s*(?:פרשת|ספר|מסכת)\s[^,]*)+$', '', title.strip()))


def find(lessons, lesson):
    """Our lesson in the public list, or None when it is not there yet or it is not certain which one it is.

    Recorded on the submission day or later, and then the whole title is ours (not only its beginning: "דרשה" is not
    "דרשה חלק ב") and the length does not contradict it. With another title only exactly our length counts.
    Two that fit equally: None, until the site shows their lengths."""
    ours, title = lesson['media_info'].get('seconds'), own_title(naming.kolhalashon_values(lesson)['title'])

    def gap(item):
        length = seconds(item['length'])
        return abs(length - ours) if length and ours else None

    recent = [(item, gap(item)) for item in lessons if item['recorded'][:10] >= lesson['day']]
    exact = [(item, off) for item, off in recent if off is not None and off <= SAME_LENGTH_SECONDS]
    named = [(item, off) for item, off in recent if title and own_title(item['title']) == title and (off is None or off <= 180)]
    both = [pair for pair in named if pair in exact]
    for fitting in (both, named, exact):
        if fitting:
            return fitting[0][0] if len(fitting) == 1 else None
    return None


def read_lessons(session):
    rav = SETTINGS['kolhalashon']['rav_site_id']
    page = browser.tab(session, SITE, f'{SITE}ravs/{rav}/1/1')
    return page.evaluate(READ_LESSONS, dict(rav=rav, order=NEWEST_FIRST))


def run(context):
    settings = SETTINGS['kolhalashon']
    uploaded = next((step for step in context.steps if step['key'] == 'kolhalashon'), None)
    if not uploaded or uploaded['state'] not in ('done', 'uncertain'):
        return 'אין קישור: השיעור לא הועלה לקול הלשון'
    context.report(None, 'מחפש את השיעור באתר קול הלשון')
    try:
        with browser.session() as session:
            found = find(read_lessons(session), context.lesson)
    except Exception as error:
        log_error(f'public list: {type(error).__name__}: {error}')
        found = None
    if found:
        return link(found['id'])
    if uploaded['state'] == 'uncertain':        # a person has to look anyway, so the email does not wait
        return 'השיעור עוד לא מופיע באתר קול הלשון'
    if time.time() - (uploaded['updated_at'] or 0) > settings['link_wait_hours'] * 3600:
        raise StepFailed(f'עברו {settings["link_wait_hours"]} שעות והשיעור עוד לא מופיע באתר קול הלשון. צריך לבדוק שם.')
    raise TryLater('השיעור עוד לא עלה לאתר קול הלשון. מייל התוצאה יישלח כשיהיה קישור.', settings['link_retry_minutes'])
