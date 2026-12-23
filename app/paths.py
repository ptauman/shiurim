"""Every path the system uses, in one place. No other module builds paths on its own."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = ROOT / 'settings.toml'
PRIVATE_SETTINGS_FILE = ROOT / 'settings.private.toml'       # addresses, links and ids; never in git
FFMPEG_DIR = ROOT / 'tools' / 'ffmpeg'

DATA = ROOT / 'data'
DATABASE = DATA / 'lessons.db'
LESSONS = DATA / 'lessons'              # one folder per lesson
INCOMING = DATA / 'incoming'            # uploads in progress
DRIVE_DOWNLOADS = DATA / 'drive-downloads'   # a note about each file Chrome downloads from Drive, until it is taken or deleted
SECRETS = DATA / 'secrets'
GOOGLE_CLIENT_FILE = SECRETS / 'google-client.json'
GOOGLE_TOKEN_FILE = SECRETS / 'google-token.json'
BROWSER_PROFILE = DATA / 'browser-profile'
CODEX_TASKS = DATA / 'codex-tasks'

# Files inside a lesson folder, by role. Named by role, never by lesson title,
# so renaming a lesson never touches (or re-creates) its media.
LESSON_FILES = {
    'source': 'source',                 # + the original extension
    'audio': 'audio.mp3',
    'whatsapp': 'whatsapp.mp4',
    'drive': 'drive.mp4',
    'hd': 'hd.mp4',
}
LESSON_LOG = 'log.txt'                  # events + error output of every step
SEND_NAMES = 'send-names'               # temporary hard links named after the lesson title
CONVERT_SCRATCH = 'converting'


def lesson_folder(lesson_id, day):
    return LESSONS / f'{lesson_id:03d}-{day}'


def ensure_folders():
    for folder in (DATA, LESSONS, INCOMING, SECRETS, CODEX_TASKS):
        folder.mkdir(parents=True, exist_ok=True)
