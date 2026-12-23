"""Lesson publishing system.

Where things are:
    __main__.py     the commands (python -m app ...): serve, connect-google, check, try-step ...
    settings.py     reads settings.toml (the project folder) - everything a person may want to change
    paths.py        every folder and file name the system uses under data/
    files.py        moving files that Windows still holds open
    lessons/        what a lesson is: its name, its plan of steps, the database, the form's actions
    media/          FFmpeg: the audio and video files a lesson needs
    steps/          one module per kind of step (Drive, YouTube, WhatsApp ...)
    connections/    the Google account and the Chrome the browser steps work in
    worker/         runs the steps in the background, one child process per step
    web/            the form: a small web server and the page

How a lesson flows:
    form (web/page) -> web/server.py -> lessons/actions.create() -> lessons/database.add_lesson(),
    which stores the steps that lessons/plan.build() lists
    -> worker/runner.py picks the next runnable step -> worker/step_process.py -> steps/<step>.run()
    -> the result is written to the database -> the form shows it.

Importing this package puts the bundled libs/ folder on sys.path.
"""

import sys
from pathlib import Path

_LIBS = Path(__file__).resolve().parent.parent / 'libs'
if _LIBS.is_dir() and str(_LIBS) not in sys.path:
    sys.path.insert(0, str(_LIBS))
