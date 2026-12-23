"""Google Drive upload step, through the Drive API.

Looks in the target folder first, so running the step again never uploads a second copy.
"""

from app.connections import google
from app.steps.common import StepFailed

FOLDER_TYPE = 'application/vnd.google-apps.folder'
CHUNK_BYTES = 32 * 1024 * 1024


def quote(value):
    return value.replace('\\', '\\\\').replace("'", "\\'")


def children(drive, parent, name, folders_only=False):
    query = f"'{parent}' in parents and name = '{quote(name)}' and trashed = false"
    if folders_only:
        query += f" and mimeType = '{FOLDER_TYPE}'"
    return drive.files().list(q=query, fields='files(id,name,size,webViewLink)', pageSize=10,
                              supportsAllDrives=True, includeItemsFromAllDrives=True).execute()['files']


def resolve_folder(drive, root_id, path):
    """'a/b' under root_id -> the id of b. Every level must exist exactly once."""
    folder = root_id
    for part in (part.strip() for part in path.split('/')):
        if not part:
            continue
        found = children(drive, folder, part, folders_only=True)
        if len(found) != 1:
            raise StepFailed(f'ב-Drive לא נמצאה תיקייה אחת בשם "{part}" (נמצאו {len(found)}). '
                             'יש לבדוק את drive בקובץ settings.toml.')
        folder = found[0]['id']
    return folder


def run(context):
    from googleapiclient.http import MediaFileUpload

    params = context.params
    path = context.file(params['file'])
    size = path.stat().st_size
    drive = google.service('drive', 'v3')
    folder = resolve_folder(drive, params['folder_id'], params['path'])

    existing = children(drive, folder, params['name'])
    if existing:
        same = [item for item in existing if int(item.get('size', -1)) == size]
        if same:
            return f'כבר קיים ב-Drive, לא הועלה שוב · {same[0]["webViewLink"]}'
        raise StepFailed(f'ב-Drive כבר יש קובץ בשם "{params["name"]}" בגודל אחר. '
                         'לא הועלה עותק נוסף. יש לבדוק ידנית.')

    context.report(0, f'מעלה ל-Drive · {params["name"]}')
    media = MediaFileUpload(str(path), chunksize=CHUNK_BYTES, resumable=True)
    request = drive.files().create(body=dict(name=params['name'], parents=[folder]), media_body=media,
                                   fields='id,size,webViewLink', supportsAllDrives=True)
    response = None
    while response is None:
        progress, response = request.next_chunk(num_retries=5)
        if progress:
            context.report(int(progress.progress() * 100), f'מעלה ל-Drive · {params["name"]}')
    if int(response.get('size', -1)) != size:
        raise StepFailed('Drive קיבל קובץ בגודל שונה מהמקור.')
    return f'"{params["name"]}" · {size / 1e6:,.0f} מ״ב · {response["webViewLink"]}'
