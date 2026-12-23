"""The Google account connection via OAuth, only for steps whose way in settings.toml is delivery.<step> = "api"
(Drive, Gmail, YouTube). Steps done in the browser do not need it.

One-time setup:  python -m app connect-google
The token is stored in data/secrets/google-token.json and refreshes itself."""

import json

from app import paths
from app.settings import SETTINGS
from app.steps.common import StepFailed

SCOPES = [
    'openid',
    'https://www.googleapis.com/auth/userinfo.email',
    'https://www.googleapis.com/auth/gmail.send',
    'https://www.googleapis.com/auth/drive',
]
YOUTUBE_API = SETTINGS['delivery']['youtube'] == 'api'
if YOUTUBE_API:
    SCOPES += ['https://www.googleapis.com/auth/youtube.upload', 'https://www.googleapis.com/auth/youtube.readonly']


def credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if not paths.GOOGLE_TOKEN_FILE.is_file():
        raise StepFailed('חשבון Google עוד לא מחובר. יש להריץ את "חיבור חשבונות.cmd".')
    creds = Credentials.from_authorized_user_file(str(paths.GOOGLE_TOKEN_FILE), SCOPES)
    if not creds.valid:
        try:
            creds.refresh(Request())
        except Exception as error:
            raise StepFailed('החיבור ל-Google פג או בוטל. יש להריץ שוב את "חיבור חשבונות.cmd". '
                             f'({type(error).__name__})') from error
        paths.GOOGLE_TOKEN_FILE.write_text(creds.to_json(), encoding='utf-8')
    return creds


def service(name, version):
    from googleapiclient.discovery import build
    return build(name, version, credentials=credentials(), cache_discovery=False)


def signed_in_email(creds):
    from google.auth.transport.requests import AuthorizedSession
    with AuthorizedSession(creds) as session:
        response = session.get('https://openidconnect.googleapis.com/v1/userinfo', timeout=20)
        response.raise_for_status()
        return response.json().get('email', '')


def connect():
    """Open the Google consent page, and keep the result only if the right account approved it."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not paths.GOOGLE_CLIENT_FILE.is_file():
        raise SystemExit(f'חסר הקובץ {paths.GOOGLE_CLIENT_FILE}. ההוראות ב-CLAUDE.md, בסעיף ההתקנה.')
    sender = SETTINGS['accounts']['sender']
    flow = InstalledAppFlow.from_client_secrets_file(str(paths.GOOGLE_CLIENT_FILE), SCOPES)
    print(f'נפתח דפדפן. יש לבחור בחשבון {sender} ולאשר את כל ההרשאות.')
    creds = flow.run_local_server(port=0, login_hint=sender, prompt='consent', access_type='offline')
    email = signed_in_email(creds)
    if email.lower() != sender.lower():
        raise SystemExit(f'אושר החשבון {email}, אבל צריך את {sender}. החיבור לא נשמר. נסו שוב.')
    paths.GOOGLE_TOKEN_FILE.write_text(creds.to_json(), encoding='utf-8')
    print(f'החשבון {email} מחובר.')


def describe_connection():
    """Read-only check for the setup report."""
    creds = credentials()
    lines = [f'Google: מחובר כ-{signed_in_email(creds)}']
    if YOUTUBE_API:
        youtube = service('youtube', 'v3')
        channels = youtube.channels().list(part='id,snippet', mine=True).execute().get('items', [])
        expected = SETTINGS['accounts']['youtube_channel_id']
        found = [item['id'] for item in channels]
        lines.append(('YouTube: הערוץ הנכון מחובר' if expected in found
                      else f'YouTube: ⚠ מחובר לערוץ {found}, אבל צריך {expected}'))
    drive = service('drive', 'v3')
    for label, key in (('ארכיון', 'archive_folder_id'), ('שיעורים', 'lessons_folder_id')):
        try:
            item = drive.files().get(fileId=SETTINGS['drive'][key], fields='name',
                                     supportsAllDrives=True).execute()
            lines.append(f'Drive: תיקיית ה{label} נמצאה ("{item["name"]}")')
        except Exception as error:
            lines.append(f'Drive: ⚠ תיקיית ה{label} לא נגישה ({type(error).__name__})')
    return lines


if __name__ == '__main__':
    print(json.dumps(describe_connection(), ensure_ascii=False, indent=1))
