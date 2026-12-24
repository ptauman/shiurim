"""The Chrome that the Playwright steps (WhatsApp, Kol HaLashon) work in.

Two ways to reach it, chosen by browser.mode in settings.toml:

  "extension" - a regular profile of the user's own Chrome (browser.chrome_profile, e.g. "Profile 1"),
                already logged in to WhatsApp and Kol HaLashon. Chrome does not allow remote control of
                regular profiles, so the connection goes through the "Playwright Extension" installed in
                that profile. With the extension's token saved (python -m app save-extension-token <token>)
                it connects without asking; without it, Chrome shows a page that asks to allow the connection.
                Each step works in its own tabs, which close when the step ends.

  "dedicated" - a separate Chrome profile in data/browser-profile, opened with a DevTools port and kept
                open between steps. Log in once: python -m app open-browser
"""

import json
import os
import re
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from app import paths
from app.settings import SETTINGS
from app.steps.common import StepFailed

EXTENSION_INSTALL_URL = 'https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm'
EXTENSION_TOKEN_FILE = paths.SECRETS / 'playwright-extension-token.txt'


def mode():
    return SETTINGS['browser'].get('mode', 'extension')


def chrome_executable():
    candidates = [SETTINGS['browser']['chrome_path']]
    for base in (os.environ.get('PROGRAMFILES'), os.environ.get('PROGRAMFILES(X86)'), os.environ.get('LOCALAPPDATA')):
        if base:
            candidates.append(str(Path(base) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe'))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise StepFailed('Chrome לא נמצא במחשב. אפשר לציין את מיקומו ב-settings.toml תחת browser.chrome_path.')


def start_detached(arguments):
    """Start Chrome so that it is not a child of this process.

    Cancelling a step kills the step's process tree, and Chrome must survive that.
    """
    if os.name == 'nt':
        # The empty string becomes "" on the command line: the window title that "start" expects first.
        # CREATE_BREAKAWAY_FROM_JOB: also outside the server's job (worker/lifetime.py), so closing the server
        # does not close Chrome either.
        subprocess.run(['cmd', '/c', 'start', '', chrome_executable(), *arguments], check=False,
                       creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB)
    else:
        subprocess.Popen([chrome_executable(), *arguments], start_new_session=True)


def open_sites(urls):
    """Open the sites in the publishing Chrome, so a person can log in."""
    if mode() == 'extension':
        check_profile()
        start_detached([f'--profile-directory={SETTINGS["browser"]["chrome_profile"]}', *urls])
    else:
        launch_dedicated(urls)


@contextmanager
def session():
    """A Playwright BrowserContext attached to the publishing Chrome."""
    from playwright.sync_api import sync_playwright

    if mode() == 'extension':
        correct_playwright()
    with sync_playwright() as playwright:
        if mode() == 'extension':
            browser = connect_extension(playwright)
        else:
            launch_dedicated()
            browser = playwright.chromium.connect_over_cdp(dedicated_endpoint(), timeout=30000)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        context.set_default_timeout(15000)
        # No "leave this site?" question: when a step is cancelled during an upload its tab must close at once.
        # Left open with nobody to answer, the old upload could end beside the one of the next attempt.
        context.add_init_script("addEventListener('beforeunload', event => event.stopImmediatePropagation(), true)")
        yield context
        # Leaving sync_playwright disconnects without closing Chrome.


# Playwright tells Chrome to pause every new worker of a page until Playwright attaches to it. Through the
# extension, a site's service worker that has to start then stays paused: WhatsApp, after a minute with no tab of it
# open, did not load for 90 seconds (Chrome gives up on the worker only then). Measured here, 22.12.2026: without
# the pause it loads in 4 seconds. Playwright has no setting for this, so its bundled file is corrected in place.
WORKER_PAUSE = re.compile(r'(this\._client\.send\("Target\.setAutoAttach",\s*\{\s*autoAttach: true,\s*'
                          r'waitForDebuggerOnStart: )true')

# Playwright asks Chrome to report every request a page sends, and Chrome then puts the whole body in the report.
# When WhatsApp starts to upload a video of 149 MB the report is so big that the connection to the extension breaks,
# the tab closes and the upload is cut. Measured here, 24.12.2026, with a local page: 14 MB passes, 149 MB breaks,
# and with the limit below 149 MB passes too. Nothing here reads the bodies, so Chrome is asked to leave them out.
UPLOAD_REPORT = re.compile(r'(session\.send\("Network\.enable")(\),\s*this\._updateProtocolRequestInterceptionForSession\()')


def correct_playwright():
    """Correct the Playwright in libs (see WORKER_PAUSE and UPLOAD_REPORT). Does nothing when it is already corrected,
    so it also repairs a libs folder that was built again."""
    import playwright

    bundle = Path(playwright.__file__).parent / 'driver' / 'package' / 'lib' / 'coreBundle.js'
    original = bundle.read_bytes().decode('utf-8')
    corrected = WORKER_PAUSE.sub(r'\1false', original)
    corrected = UPLOAD_REPORT.sub(r'\1, { maxPostDataSize: 1 }\2', corrected)
    if corrected != original:
        new = bundle.with_name(bundle.name + '.new')
        new.write_bytes(corrected.encode('utf-8'))
        os.replace(new, bundle)


def tab(context, url_prefix, url):
    """Reuse a tab that is already on the site, or open one."""
    for page in context.pages:
        if page.url.startswith(url_prefix):
            page.bring_to_front()
            return page
    # Through the extension, a session starts with one blank tab of its own: use it.
    blank = [page for page in context.pages if page.url in ('about:blank', 'chrome://newtab/')]
    page = blank[0] if blank else context.new_page()
    navigate(page, url, url_prefix)
    page.bring_to_front()
    return page


def navigate(page, url, url_prefix):
    """Go to url and wait until the page itself says it is there.

    Through the extension, Playwright's navigation events are unreliable: sometimes the page loads and the
    event never arrives (and page.url stays stale). So the events are not trusted; the document is asked.
    """
    from playwright.sync_api import Error

    try:
        page.goto(url, wait_until='commit', timeout=20000)
    except Error:
        pass
    if not wait_for_url(page, url_prefix):
        raise StepFailed(f'הדף {url} לא נטען בדפדפן.')


def wait_for_url(page, url_prefix, seconds=60):
    """Wait until the tab shows a loaded page whose address starts with url_prefix. True if it did.

    Asks the document itself, because through the extension page.url and the load events can lag behind.
    """
    from playwright.sync_api import Error

    deadline = time.monotonic() + seconds
    while True:
        # Decided before asking: a page that hangs while loading (WhatsApp, after a long break) holds the question
        # itself until long after the deadline, and by then it is usually ready. So there is always one more look.
        last_look = time.monotonic() >= deadline
        try:
            # A function, not an expression: sites such as WhatsApp forbid evaluating strings (CSP).
            if page.evaluate('prefix => location.href.startsWith(prefix) && document.readyState !== "loading"', url_prefix):
                return True
        except Error:
            pass        # the document is being replaced right now
        if last_look:
            return False
        time.sleep(1)


# ── "extension" mode ──────────────────────────────────────────────────────────────────────────

def chrome_user_data():
    return Path(os.environ['LOCALAPPDATA']) / 'Google' / 'Chrome' / 'User Data'


def check_profile():
    """Make sure browser.chrome_profile is the profile of browser.profile_account, not someone else's."""
    profile = SETTINGS['browser']['chrome_profile']
    expected = SETTINGS['browser'].get('profile_account', '').lower()
    try:
        state = json.loads((chrome_user_data() / 'Local State').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise StepFailed('לא נמצאו פרופילי Chrome במחשב הזה.')
    profiles = state.get('profile', {}).get('info_cache', {})
    if profile not in profiles:
        known = ', '.join(f'{folder} ({info.get("user_name") or info.get("name")})' for folder, info in profiles.items())
        raise StepFailed(f'פרופיל ה-Chrome "{profile}" לא קיים. הפרופילים במחשב: {known}')
    actual = profiles[profile].get('user_name', '').lower()
    if expected and actual != expected:
        raise StepFailed(f'פרופיל ה-Chrome "{profile}" שייך ל-{actual or "אף חשבון"} ולא ל-{expected}.')


def extension_token():
    if EXTENSION_TOKEN_FILE.is_file():
        return EXTENSION_TOKEN_FILE.read_text(encoding='utf-8').strip()
    return ''


def save_extension_token(token):
    EXTENSION_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    EXTENSION_TOKEN_FILE.write_text(token.strip(), encoding='utf-8')


def chrome_is_running():
    if os.name != 'nt':
        return True
    result = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq chrome.exe', '/NH'], capture_output=True, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return 'chrome.exe' in result.stdout.lower()


def connect_extension(playwright):
    profile = SETTINGS['browser']['chrome_profile']
    check_profile()
    if not chrome_is_running():
        # Playwright would start Chrome itself, as its own child, and then cancelling the step would close
        # the user's Chrome. Start it detached first, without a window; Playwright then only adds a tab to it.
        start_detached([f'--profile-directory={profile}', '--no-startup-window'])
        time.sleep(3)
    token = extension_token()
    headers = {
        'x-playwright-extension-client-name': 'הפצת שיעורים',
        # No tab group: Chrome saves every closed group to the bookmarks bar, one more for each step.
        'x-playwright-extension-tab-group': 'false',
        'x-playwright-extension-close-tabs-on-disconnect': 'true',
    }
    if token:
        headers['x-playwright-extension-token'] = token
        headers['x-playwright-extension-background'] = 'true'
    try:
        return playwright.chromium.connect_over_cdp(f'extension://chrome/{quote(profile)}', headers=headers,
                                                    timeout=60000 if token else 180000, no_defaults=True)
    except Exception as error:
        text = str(error)
        if 'not found in' in text:
            raise StepFailed(f'התוסף Playwright Extension לא מותקן בפרופיל "{profile}". להתקנה: {EXTENSION_INSTALL_URL}')
        if 'did not connect' in text:
            advice = 'הטוקן של התוסף שגוי' if token else 'לא אושר החיבור בדף שנפתח ב-Chrome'
            raise StepFailed(f'החיבור ל-Chrome דרך התוסף לא הצליח ({advice}). פירוט: {text.splitlines()[0]}')
        raise


# ── "dedicated" mode ──────────────────────────────────────────────────────────────────────────

def dedicated_endpoint():
    return f'http://127.0.0.1:{SETTINGS["browser"]["debugging_port"]}'


def dedicated_is_running():
    try:
        with urllib.request.urlopen(dedicated_endpoint() + '/json/version', timeout=2):
            return True
    except OSError:
        return False


def launch_dedicated(urls=()):
    """Start the dedicated publishing Chrome if it is not already open."""
    if dedicated_is_running():
        return
    start_detached([f'--remote-debugging-port={SETTINGS["browser"]["debugging_port"]}',
                    f'--user-data-dir={paths.BROWSER_PROFILE}', '--no-first-run', '--no-default-browser-check', *urls])
    deadline = time.monotonic() + 30
    while not dedicated_is_running():
        if time.monotonic() > deadline:
            raise StepFailed('Chrome של ההפצה לא נפתח בזמן.')
        time.sleep(0.5)
