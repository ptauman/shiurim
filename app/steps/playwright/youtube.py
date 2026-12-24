"""YouTube step with a fixed browser script (Playwright), in YouTube Studio, in the publishing Chrome.

Why not the API: the publishing account only has editor permission on the channel (it belongs to another account),
and YouTube does not let such accounts use its API. In Studio an editor can upload and publish.

The step: look for the lesson among the channel's latest videos. A public copy is reused. Otherwise:
"upload" dialog -> choose the file -> title, "not made for kids" -> "next" up to the visibility page ->
wait until the whole file is on YouTube -> "publish" -> check in the video list that it has the right visibility.
Until the "publish" click there is only a draft that nobody sees.

YouTube may show a published video as "pending" for a long time, mostly a heavy one. Then the step asks to be tried
again later, and remembers the video (media_info['youtube']): the next attempts only look at it, and do not upload.

Element ids and names below come from Studio's page. They do not depend on its language; the texts in VISIBILITY do.
When Studio changes, this is the place to fix.
Check without uploading:  python -m app try-step <lesson id> youtube
"""

import re
import time

from app.connections import browser
from app.lessons import naming
from app.lessons.plan import source_extension
from app.settings import SETTINGS
from app.steps.common import StepFailed, StepUncertain, TryLater, log_error

STUDIO = 'https://studio.youtube.com/'
PAGES_TO_SEARCH = 4                    # 4 x 30 latest videos
DURATION_TOLERANCE = 3                 # seconds
UPLOAD_TIMEOUT_SECONDS = 4 * 60 * 60
PUBLISH_SECONDS = 20                   # Studio saves in the background after the click
CONFIRM_TIMEOUT_SECONDS = 120

VIDEO_LIST = {
    'row': 'ytcp-video-row',
    'next_page': 'ytcp-icon-button#navigate-after:not([disabled]):not([aria-disabled="true"])',
}
DIALOG = {
    'dialog': 'ytcp-uploads-dialog',
    'file_input': 'ytcp-uploads-dialog input[type="file"]',
    'close': '#ytcp-uploads-dialog-close-button',
    'title': 'ytcp-uploads-dialog #title-textarea #textbox',
    'not_for_kids': 'ytcp-uploads-dialog tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]',
    'next': 'ytcp-uploads-dialog #next-button',
    'visibility': 'ytcp-uploads-dialog tp-yt-paper-radio-button[name="{name}"]',      # PUBLIC / UNLISTED / PRIVATE
    'publish': 'ytcp-uploads-dialog #done-button',
    'video_link': 'ytcp-uploads-dialog a[href*="youtu.be/"], ytcp-uploads-dialog a[href*="/shorts/"]',
    'progress': 'ytcp-uploads-dialog ytcp-video-upload-progress',
    'error': 'ytcp-uploads-dialog #error-message',
}
UPLOADING_TEXT = re.compile(r'(הועלו|מעלה|Uploading|uploaded)\D{0,12}\d{1,2}\s*%|(?<!\d)\d{1,2}\s*%\D{0,12}(הועלו|uploaded)', re.I)
WARNING_DIALOG = 'ytcp-prechecks-warning-dialog'    # "we are still checking your video" / "a problem was found"
VISIBILITY = {                                       # settings.toml youtube.privacy -> the text in the video list
    'public': ('גלוי לכולם', 'Public'),
    'unlisted': ('לא רשום', 'Unlisted'),
    'private': ('פרטי', 'Private'),
}
PENDING = ('בהמתנה', 'Pending')                      # published, and YouTube is still working on it

# Runs in the page: the videos in the list, as [{id, title, visibility, duration}].
READ_ROWS = """rows => rows.map(row => {
  const text = selector => (row.querySelector(selector)?.innerText || '').trim();
  const link = row.querySelector('a[href*="/video/"]')?.getAttribute('href') || '';
  return {
    id: (link.match(/\\/video\\/([\\w-]+)/) || [])[1] || '',
    title: text('#video-title'),
    visibility: text('.tablecell-visibility'),
    duration: (text('.tablecell-video').match(/(?:\\d+:)?\\d{1,2}:\\d{2}/) || [''])[0],
  };
})"""


# ── The channel's videos ──────────────────────────────────────────────────────────────────────

def videos_url():
    channel = SETTINGS['accounts']['youtube_channel_id']
    return f'{STUDIO}channel/{channel}/videos/upload?c={channel}'


def open_channel(session):
    """The channel's video list, newest first."""
    reused = any(page.url.startswith(STUDIO) for page in session.pages)
    page = browser.tab(session, STUDIO, videos_url())
    if reused:                           # it may show another page of the list, where the newest videos are missing
        browser.navigate(page, videos_url(), STUDIO)
    wait_for_videos(page)
    return page


def wait_for_videos(page):
    channel = SETTINGS['accounts']['youtube_channel_id']
    if not browser.wait_for_url(page, f'{STUDIO}channel/{channel}/', seconds=30):
        raise StepFailed('YouTube Studio לא נפתח בערוץ הנכון. צריך לוודא שפרופיל ההפצה מחובר ל-YouTube '
                         f'ושיש לו הרשאת עריכה בערוץ {channel}.')
    try:
        page.locator(VIDEO_LIST['row']).first.wait_for(timeout=45000)
    except Exception as error:
        raise StepFailed('רשימת הסרטונים של הערוץ לא נטענה ב-YouTube Studio.') from error


def read_rows(page):
    return page.locator(VIDEO_LIST['row']).evaluate_all(READ_ROWS)


def duration_seconds(text):
    """'1:02:03' -> 3723, '' -> None (a draft that is still being processed shows no length)"""
    if not text:
        return None
    seconds = 0
    for part in text.split(':'):
        seconds = seconds * 60 + int(part)
    return seconds


def comparable(title):
    """One form for spaces and for the three ways to write gershayim (תרנ"ח, תרנ״ח, תרנ''ח)."""
    return ' '.join(title.split()).replace("''", '"').replace('״', '"').replace('׳׳', '"')


def matches(video, title, seconds):
    if comparable(video['title']) != comparable(title):
        return False
    length = duration_seconds(video['duration'])
    return not seconds or length is None or abs(length - seconds) <= DURATION_TOLERANCE


def read_full_rows(page, previous=()):
    """The page's rows once they are all filled in and stopped changing. previous: the rows of the page before,
    which stay on the screen until the next ones arrive."""
    deadline, last = time.monotonic() + 30, None
    while time.monotonic() < deadline:
        rows = read_rows(page)
        full = rows and all(row['id'] and row['title'] for row in rows)
        if full and rows == last and not (previous and rows[0]['id'] == previous[0]['id']):
            return rows
        last = rows
        time.sleep(0.7)
    raise StepFailed('רשימת הסרטונים של YouTube לא נטענה עד הסוף. לא הועלה כלום.')


def newest_videos(page):
    videos, rows = [], ()
    for number in range(PAGES_TO_SEARCH):
        rows = read_full_rows(page, previous=rows)
        videos += rows
        next_page = page.locator(VIDEO_LIST['next_page'])
        if number + 1 == PAGES_TO_SEARCH or not next_page.count():
            break
        next_page.first.click()
    return videos


def find_existing(page, title, seconds):
    return [video for video in newest_videos(page) if matches(video, title, seconds)]


# ── The upload dialog ─────────────────────────────────────────────────────────────────────────

def open_upload_dialog(page):
    channel = SETTINGS['accounts']['youtube_channel_id']
    browser.navigate(page, f'{STUDIO}channel/{channel}/videos/upload?d=ud&c={channel}', f'{STUDIO}channel/{channel}/')
    try:
        page.locator(DIALOG['file_input']).first.wait_for(state='attached', timeout=45000)
    except Exception as error:
        raise StepFailed('חלון ההעלאה של YouTube לא נפתח. לא הועלה כלום.') from error


def dialog_error(page):
    """The red message inside the dialog (daily limit, unsupported file ...), or ''."""
    for message in page.locator(DIALOG['error']).all():
        if message.is_visible() and message.inner_text().strip():
            return ' '.join(message.inner_text().split())
    return ''


def fill_details(page, title):
    box = page.locator(DIALOG['title']).first
    deadline = time.monotonic() + 120
    while not box.is_visible():
        if problem := dialog_error(page):
            raise StepFailed(f'YouTube לא קיבל את הקובץ: {problem}')
        if time.monotonic() > deadline:
            raise StepFailed('טופס הפרטים של YouTube לא נפתח אחרי בחירת הקובץ. ייתכן שנשארה טיוטה בערוץ.')
        time.sleep(1)
    # Studio writes the file name into the title by itself, a moment after the form opens: check that ours stayed.
    for _ in range(5):
        box.fill(title)
        time.sleep(2)
        if ' '.join(box.inner_text().split()) == ' '.join(title.split()):
            break
    else:
        raise StepFailed('לא הצלחתי למלא את הכותרת ב-YouTube. נשארה טיוטה בערוץ, לא פורסם כלום.')
    page.locator(DIALOG['not_for_kids']).first.click()


def choose_visibility(page, privacy):
    """Click "next" until the visibility page, and choose there."""
    choice = page.locator(DIALOG['visibility'].format(name=privacy.upper())).first
    for _ in range(6):
        if choice.is_visible():
            choice.click()
            if choice.get_attribute('aria-checked') != 'true':
                raise StepFailed('לא הצלחתי לבחור את מצב הפרסום ב-YouTube. נשארה טיוטה בערוץ, לא פורסם כלום.')
            return
        page.locator(DIALOG['next']).first.click()
        time.sleep(1.5)
    raise StepFailed('לא הגעתי למסך הפרסום של YouTube. נשארה טיוטה בערוץ, לא פורסם כלום.')


def video_id(page):
    link = page.locator(DIALOG['video_link']).first
    link.wait_for(state='attached', timeout=120000)
    return re.search(r'(?:youtu\.be|shorts)/([\w-]+)', link.get_attribute('href')).group(1)


def wait_for_upload(context, page):
    """Wait until the whole file is on YouTube. Closing the tab earlier would cut the upload off."""
    progress = page.locator(DIALOG['progress']).first
    deadline, last_percent, quiet_checks = time.monotonic() + UPLOAD_TIMEOUT_SECONDS, None, 0
    while time.monotonic() < deadline:
        if problem := dialog_error(page):
            raise StepFailed(f'ההעלאה ל-YouTube נכשלה: {problem}')
        # The "uploading" attribute is there only while bytes are being sent (then come processing and checks).
        # A percentage in the text means it still uploads, even if the attribute is missing for a moment.
        if progress.get_attribute('uploading') is None and not UPLOADING_TEXT.search(progress.inner_text()):
            quiet_checks += 1
            if quiet_checks >= 3:
                return
        else:
            quiet_checks = 0
            percent = re.search(r'(\d{1,3})\s*%', progress.inner_text())
            if percent and percent.group(1) != last_percent:
                last_percent = percent.group(1)
                context.report(int(last_percent), 'מעלה ל-YouTube')
        time.sleep(3)
    raise StepFailed('ההעלאה ל-YouTube לא הסתיימה בזמן. נשארה טיוטה בערוץ, לא פורסם כלום.')


def publish(page, video):
    """Click "publish" and give Studio time to save. The dialog may stay open while YouTube checks the video,
    so it says nothing about success: confirm_visibility() does."""
    page.locator(DIALOG['publish']).first.click()
    deadline = time.monotonic() + PUBLISH_SECONDS
    while time.monotonic() < deadline:
        # YouTube asks "publish anyway?" when its checks found a problem or are still running. A person decides.
        warning = page.locator(WARNING_DIALOG).first
        if warning.count() and warning.is_visible():
            raise StepFailed(f'YouTube מבקש אישור לפני הפרסום: "{" ".join(warning.inner_text().split())[:200]}". '
                             f'הסרטון נשאר כטיוטה. צריך לפרסם אותו ב-Studio: {STUDIO}video/{video}/edit')
        time.sleep(1)


def is_visible_as(shown, privacy):
    return shown.startswith(VISIBILITY[privacy])


def wait_for_visibility(page, video, privacy):
    """What the video list shows for the new video: the visibility we asked for, or the last one seen in the time we
    wait here ('' = the video is not in the list)."""
    deadline, shown = time.monotonic() + CONFIRM_TIMEOUT_SECONDS, ''
    while time.monotonic() < deadline:
        try:
            browser.navigate(page, videos_url(), STUDIO)
            wait_for_videos(page)
            shown = next((row['visibility'] for row in read_rows(page) if row['id'] == video), '')
        except Exception as error:      # a slow load says nothing about the video, which is already published
            log_error(f'video list: {type(error).__name__}: {error}')
        if is_visible_as(shown, privacy):
            break
        time.sleep(8)
    return shown


# ── Published, but not shown as we asked yet ──────────────────────────────────────────────────

def look_again(uploaded):
    """The published video as the list shows it now, or None when it is not there."""
    with browser.session() as session:
        return next((video for video in newest_videos(open_channel(session)) if video['id'] == uploaded['id']), None)


def try_later(context, uploaded, shown):
    """Ask to be tried again later. After youtube.check_wait_hours, or when the list keeps showing something that will
    not change by itself (a draft, private), a person has to look."""
    settings = SETTINGS['youtube']
    expired = time.time() - uploaded['published_at'] > settings['check_wait_hours'] * 3600
    may_change = not shown or shown.startswith(PENDING) or context.attempts == 1
    if expired or not may_change:
        raise StepUncertain(f'הסרטון הועלה, אבל ברשימה של YouTube מופיע "{shown or "לא נמצא"}" ולא '
                            f'"{VISIBILITY[settings["privacy"]][0]}". צריך לבדוק: {STUDIO}video/{uploaded["id"]}/edit')
    raise TryLater('הסרטון הועלה, ו-YouTube עוד מעבד אותו.', settings['check_retry_minutes'], dict(youtube=uploaded))


# ── The step ──────────────────────────────────────────────────────────────────────────────────

def run(context):
    title = naming.youtube_title(context.lesson['title'])
    if len(title) > 100 or '<' in title or '>' in title:
        raise StepFailed('כותרת YouTube ארוכה מ-100 תווים או מכילה < >. יש לקצר את שם השיעור.')
    privacy = SETTINGS['youtube']['privacy']
    if privacy not in VISIBILITY:
        raise StepFailed('settings.toml: youtube.privacy צריך להיות public, unlisted או private.')

    if uploaded := context.lesson['media_info'].get('youtube'):       # an earlier attempt published it
        context.report(None, 'בודק אם הסרטון כבר זמין ב-YouTube')
        try:
            video = look_again(uploaded)
        except Exception as error:
            log_error(f'video list: {type(error).__name__}: {error}')
            try_later(context, uploaded, '')
        if video and is_visible_as(video['visibility'], privacy):
            return f'הועלה · https://youtu.be/{video["id"]}'
        if video or context.attempts > 1:
            try_later(context, uploaded, video['visibility'] if video else '')
        # Not in the channel any more, and a person pressed "try again": it was deleted, so upload it again.

    with browser.session() as session:
        context.report(None, 'מחפש עותק קיים בערוץ')
        page = open_channel(session)
        existing = find_existing(page, title, context.lesson['media_info'].get('seconds'))
        public = [video for video in existing if video['visibility'].startswith(VISIBILITY['public'])]
        if public:
            return f'נמצא עותק ציבורי קיים, לא הועלה שוב · https://youtu.be/{public[0]["id"]}'
        if pending := [video for video in existing if video['visibility'].startswith(PENDING)]:
            try_later(context, dict(id=pending[0]['id'], published_at=time.time()), pending[0]['visibility'])
        if existing:
            raise StepFailed(f'נמצא בערוץ סרטון באותו שם, במצב "{existing[0]["visibility"]}": '
                             f'{STUDIO}video/{existing[0]["id"]}/edit — '
                             'צריך להחליט ידנית: לפרסם אותו, או למחוק ולנסות שוב.')

        open_upload_dialog(page)
        if context.dry_run:
            page.locator(DIALOG['close']).first.click()
            return f'בדיקה בלבד: אין עותק קיים וחלון ההעלאה נפתח, לא הועלה כלום · "{title}"'

        name = context.lesson['title'] + source_extension(context.lesson)
        with context.file_named(context.params['file'], name) as path:
            context.report(0, 'מעלה ל-YouTube')
            page.locator(DIALOG['file_input']).first.set_input_files(str(path))
            fill_details(page, title)
            video = video_id(page)
            choose_visibility(page, privacy)
            wait_for_upload(context, page)
        context.report(None, 'מפרסם ב-YouTube')
        publish(page, video)
        shown = wait_for_visibility(page, video, privacy)
    if not is_visible_as(shown, privacy):
        try_later(context, dict(id=video, published_at=time.time()), shown)
    return f'הועלה · https://youtu.be/{video}'
