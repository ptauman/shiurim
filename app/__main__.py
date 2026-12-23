"""Command line entry point. Run from the project folder:

    python -m app serve [--open]          the server and the form (what "הפעלת השרת.cmd" runs)
    pythonw -m app serve --open --background      the same without a window (what the desktop shortcut runs):
                                          the output goes to data/server.log, the form has a stop button
    python -m app connect-google          only for delivery = "api": connect the Google account
    python -m app open-browser            open the publishing Chrome to log in to WhatsApp and Kol HaLashon
    python -m app check                   read-only check of every connection
    python -m app try-step <id> <step>    run any step done in the browser, without the final send
    python -m app save-extension-token T  save the Playwright Extension token (browser.mode = "extension")
"""

import os
import socket
import subprocess
import sys
import threading


def lock_single_server():
    """The open lock file, or None if a server is already running. Two servers would send every lesson twice.

    The lock belongs to the process: Windows releases it when the server ends, however it ends."""
    import msvcrt

    from app import paths

    paths.ensure_folders()
    lock = (paths.DATA / 'server.lock').open('a+b')
    try:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        return None
    return lock


def show_page(url):
    """Open the form in the default browser, outside the server's job (worker/lifetime.py): a browser that was
    started by the server would otherwise be closed together with it."""
    subprocess.run(['cmd', '/c', 'start', '', url], check=False,
                   creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB)


def serve(open_page):
    from werkzeug.serving import WSGIRequestHandler, make_server

    class QuietRequests(WSGIRequestHandler):
        """The open form asks for news every 2 seconds. Those lines would bury everything else in the window."""

        def log_request(self, code='-', size='-'):
            if not (self.path == '/api/state' and str(code) == '200'):
                super().log_request(code, size)

    from app import paths
    from app.lessons import database
    from app.settings import SETTINGS, simulation
    from app.web.server import app
    from app.worker.importer import importer
    from app.worker.lifetime import tie_children_to_this_process
    from app.worker.runner import Runner

    port = SETTINGS['server']['port']
    url = f'http://127.0.0.1:{port}/'
    lock = lock_single_server()         # held in this variable until the server ends
    if lock is None:
        print(f'השרת כבר פועל: {url}')
        if open_page:
            show_page(url)
        return

    # The address must be ours before the worker starts: otherwise it would begin to deliver and then die.
    with socket.socket() as probe:
        probe.settimeout(0.5)
        taken = probe.connect_ex(('127.0.0.1', port)) == 0
    try:
        server = None if taken else make_server(
            '127.0.0.1', port, app, threaded=True, request_handler=QuietRequests)
    except (OSError, SystemExit):
        server = None
    if server is None:
        sys.exit(f'תוכנה אחרת במחשב משתמשת ב-{url}. צריך לסגור אותה, או לשנות את server.port בקובץ settings.toml.')

    tie_children_to_this_process()
    database.create()
    for leftover in paths.INCOMING.glob('*.part'):      # uploads cut off when the server last stopped
        leftover.unlink(missing_ok=True)
    runner = Runner()
    runner.start()
    print(f'השרת פועל: {url}')
    print('מצב הדמיה: שום דבר לא נשלח באמת.' if simulation() else 'מצב הפצה אמיתית.')
    print('לעצירה: הכפתור "כיבוי השרת" בטופס (או סגירת החלון הזה, אם יש חלון).')
    # The stop button. The short delay lets the answer reach the page first.
    app.config['STOP_SERVER'] = lambda: threading.Timer(.5, server.shutdown).start()
    if open_page:
        threading.Timer(1, show_page, (url,)).start()
    try:
        server.serve_forever()
    finally:
        importer.close()
        runner.stop()
    print('השרת נעצר.')


def serve_in_background(open_page):
    """No window: everything that would be printed goes to a file, and a failure to start shows a message box."""
    import ctypes
    import traceback

    from app import paths

    paths.ensure_folders()
    log = paths.DATA / 'server.log'
    too_long = log.is_file() and log.stat().st_size > 5_000_000
    sys.stdout = sys.stderr = log.open('w' if too_long else 'a', encoding='utf-8', buffering=1)
    try:
        serve(open_page)
    except BaseException as error:
        traceback.print_exc()
        reason = str(error) if isinstance(error, SystemExit) else f'{type(error).__name__}: {error}'
        right_to_left, on_top, error_icon = 0x180000, 0x40000, 0x10
        ctypes.windll.user32.MessageBoxW(None, f'השרת לא פועל.\n\n{reason}\n\nפרטים: {log}', 'הפצת שיעורים',
                                         right_to_left | on_top | error_icon)
        sys.exit(1)


def check():
    from app.connections import browser, google
    from app.settings import SETTINGS
    from app.steps.playwright import drive, email, kolhalashon, whatsapp, youtube

    delivery = SETTINGS['delivery']

    def section(title, function):
        print(f'\n── {title}')
        try:
            for line in function() or []:
                print('  ' + line)
        except BaseException as error:
            print(f'  ⚠ {error}')

    def check_whatsapp():
        with browser.session() as session:
            page = browser.tab(session, whatsapp.URL, whatsapp.URL)
            whatsapp.wait_until_ready(page)
            lines = ['וואטסאפ מחובר']
            for key in ('main_group', 'daf_group', 'sfat_hebrew_group'):
                group = SETTINGS['whatsapp'][key]
                whatsapp.open_chat(page, group)
                lines.append(f'הקבוצה נמצאה: {group}')
            return lines

    def check_kolhalashon():
        with browser.session() as session:
            kolhalashon.open_explorer(session)
            return ['קול הלשון מחובר']

    def check_youtube():
        with browser.session() as session:
            videos = youtube.read_rows(youtube.open_channel(session))
            return [f'הערוץ פתוח ב-YouTube Studio. הסרטון האחרון: {videos[0]["title"]} ({videos[0]["visibility"]})']

    section('וואטסאפ (דפדפן ההפצה)', check_whatsapp)
    section('קול הלשון (דפדפן ההפצה)', check_kolhalashon)
    if delivery['youtube'] == 'playwright':
        section('YouTube Studio (דפדפן ההפצה)', check_youtube)
    if delivery['drive'] == 'playwright':
        section('Drive (דפדפן ההפצה)', drive.describe)
    if delivery['email'] == 'playwright':
        section('Gmail (דפדפן ההפצה)', email.describe)
    if 'api' in delivery.values():
        section('Google API', google.describe_connection)


def try_step(lesson_id, key):
    """Run a browser step in the foreground, with PUBLISH_DRY_RUN=1: everything except the final click."""
    os.environ['PUBLISH_DRY_RUN'] = '1'
    from app.lessons import database, plan
    from app.steps import handler_for
    from app.settings import SETTINGS
    from app.steps.common import Context

    with database.connect() as db:
        lesson = database.get_lesson(lesson_id, db)
        steps = database.lesson_with_steps(db, lesson_id)['steps']
    step = plan.find(lesson, key)
    if step is None or SETTINGS['delivery'].get(step['action']) in (None, 'api'):
        sys.exit('try-step works only for steps done in the browser (the others have no "dry" mode).')
    print(handler_for(step['action'], ignore_simulation=True)(Context(lesson=lesson, step=step, attempts=1, steps=steps)))


def main(arguments):
    command = arguments[0] if arguments else 'serve'
    if command == 'serve':
        (serve_in_background if '--background' in arguments else serve)('--open' in arguments)
    elif command == 'connect-google':
        from app.connections import google
        google.connect()
    elif command == 'open-browser':
        from app.connections import browser
        from app.settings import SETTINGS
        browser.open_sites(['https://web.whatsapp.com/', SETTINGS['kolhalashon']['explorer_url']])
        print('דפדפן ההפצה פתוח. יש להתחבר לוואטסאפ (סריקת QR) ולקול הלשון.')
    elif command == 'save-extension-token' and len(arguments) == 2:
        from app.connections import browser
        browser.save_extension_token(arguments[1])
        print('הטוקן של התוסף נשמר.')
    elif command == 'check':
        check()
    elif command == 'try-step' and len(arguments) == 3:
        try_step(int(arguments[1]), arguments[2])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == '__main__':
    if sys.stdout:                      # None under pythonw, which has no window
        sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
