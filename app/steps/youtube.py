"""YouTube step, through the YouTube Data API: reuse an existing public copy, or upload the source.

Note: Google locks videos uploaded by an API project that has not passed its audit to "private".
Until the audit passes, the step finishes with a warning in its receipt instead of a public video.
"""

import re

from app.connections import google
from app.lessons import naming
from app.settings import SETTINGS
from app.steps.common import StepFailed

CHUNK_BYTES = 32 * 1024 * 1024
PAGES_TO_SEARCH = 4            # 4 x 50 most recent uploads
DURATION_TOLERANCE = 3         # seconds


def iso_seconds(duration):
    """'PT1H2M3S' -> 3723"""
    match = re.fullmatch(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', duration or '')
    if not match:
        return None
    days, hours, minutes, seconds = (int(value or 0) for value in match.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def uploads_playlist(youtube):
    expected = SETTINGS['accounts']['youtube_channel_id']
    for channel in youtube.channels().list(part='contentDetails', mine=True).execute().get('items', []):
        if channel['id'] == expected:
            return channel['contentDetails']['relatedPlaylists']['uploads']
    raise StepFailed(f'החיבור ל-YouTube אינו לערוץ {expected}. יש לחבר מחדש ולבחור את הערוץ הנכון.')


def find_existing(youtube, title, seconds):
    playlist, page, ids = uploads_playlist(youtube), None, []
    for _ in range(PAGES_TO_SEARCH):
        response = youtube.playlistItems().list(part='snippet', playlistId=playlist, maxResults=50,
                                                pageToken=page).execute()
        ids += [item['snippet']['resourceId']['videoId'] for item in response.get('items', [])
                if item['snippet']['title'].strip() == title]
        page = response.get('nextPageToken')
        if not page:
            break
    if not ids:
        return []
    videos = youtube.videos().list(part='status,contentDetails', id=','.join(ids[:50])).execute()['items']
    if seconds:
        videos = [video for video in videos
                  if abs((iso_seconds(video['contentDetails']['duration']) or 0) - seconds) <= DURATION_TOLERANCE]
    return videos


def run(context):
    from googleapiclient.http import MediaFileUpload

    title = naming.youtube_title(context.lesson['title'])
    if len(title) > 100 or '<' in title or '>' in title:
        raise StepFailed('כותרת YouTube ארוכה מ-100 תווים או מכילה < >. יש לקצר את שם השיעור.')
    youtube = google.service('youtube', 'v3')

    context.report(None, 'מחפש עותק קיים בערוץ')
    existing = find_existing(youtube, title, context.lesson['media_info'].get('seconds'))
    public = [video for video in existing if video['status']['privacyStatus'] == 'public']
    if public:
        return f'נמצא עותק ציבורי קיים, לא הועלה שוב · https://youtu.be/{public[0]["id"]}'
    if existing:
        raise StepFailed(f'נמצא בערוץ סרטון באותו שם ובאותו אורך, אבל הוא '
                         f'{existing[0]["status"]["privacyStatus"]}: https://youtu.be/{existing[0]["id"]} — '
                         'צריך להחליט ידנית: לפרסם אותו, או למחוק ולנסות שוב.')

    privacy = SETTINGS['youtube']['privacy']
    body = dict(snippet=dict(title=title, categoryId=SETTINGS['youtube']['category_id']),
                status=dict(privacyStatus=privacy, selfDeclaredMadeForKids=False))
    media = MediaFileUpload(str(context.file(context.params['file'])), chunksize=CHUNK_BYTES, resumable=True,
                            mimetype='application/octet-stream')
    request = youtube.videos().insert(part='snippet,status', body=body, media_body=media)
    response = None
    while response is None:
        progress, response = request.next_chunk(num_retries=5)
        if progress:
            context.report(int(progress.progress() * 100), 'מעלה ל-YouTube')
    video = response['id']
    actual = youtube.videos().list(part='status', id=video).execute()['items'][0]['status']['privacyStatus']
    receipt = f'הועלה · https://youtu.be/{video}'
    if actual != privacy:
        receipt += (f' · ⚠ YouTube קבע "{actual}" במקום "{privacy}" '
                    '(כנראה כי פרויקט ה-API עוד לא עבר ביקורת של Google). צריך לשנות ידנית ב-Studio.')
    return receipt
